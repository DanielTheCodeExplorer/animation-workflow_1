"""Fit an editable garment copy to an upright, front-facing character in Blender.

Select the garment, then Shift-select the body last. Run this script in Object
Mode, or specify --body and --garment. For any wearable, --group selects a
vertex group on the body to fit around. Align the garment with this region
before running. Only use --refit to discard edits on an existing fit.
"""

import argparse
import json
from pathlib import Path
import sys
import tempfile

import bmesh
import bpy
from mathutils import Matrix
import numpy as np


def coordinates(obj):
    points = np.empty((len(obj.data.vertices), 3), dtype=np.float64)
    obj.data.vertices.foreach_get('co', points.ravel())
    world = np.array(obj.matrix_world)
    return points @ world[:3, :3].T + world[:3, 3]


def section(points, height, side=0, half_width=None):
    """Measure the centre and radii of a narrow horizontal slice."""
    layer = points[np.abs(points[:, 2] - height) < .006]
    if half_width is not None:
        layer = layer[np.abs(layer[:, 0]) < half_width]
    if side:
        layer = layer[layer[:, 0]*side > 0]
    if len(layer) < 4:
        raise ValueError(f'Cannot measure a cross section at {height:.2f}. Check the pose.')
    low, high = layer[:, :2].min(0), layer[:, :2].max(0)
    if min(high-low) < .002:
        raise ValueError('Section too thin to fit')
    return (high+low)/2, (high-low)/2


def open_trousers(mesh, trim):
    """Cut just inside the generated caps, retaining the outside surface."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        for level, normal in [(trim, -1), (1-trim, 1)]:
            bmesh.ops.bisect_plane(
                bm, geom=list(bm.verts)+list(bm.edges)+list(bm.faces),
                plane_co=(0, 0, level), plane_no=(0, 0, normal), clear_outer=True)
            boundary = [v for v in bm.verts if abs(v.co.z-level) < 1e-5 and v.is_boundary]
            if len(boundary) < 6 or not all(any(v.co.x*s > 0 for v in boundary) for s in (-1, 1)):
                raise ValueError('Could not open the waist or both ankles. Check the trim setting.')
        bm.to_mesh(mesh)
    finally:
        bm.free()


def fit_region(mesh, body, group, settings):
    """Fit to the bounds of any marked region, preserving the garment's orientation."""
    if group:
        weights = body.vertex_groups.get(group)
        if weights is None:
            raise ValueError(f'No vertex group {group} on {body.name}')
        indices = [v.index for v in body.data.vertices
                   if any(g.group == weights.index and g.weight > 0 for g in v.groups)]
        region = coordinates(body)[indices]
        if len(region) < 3:
            raise ValueError('Mark the body surface covered by the garment in the vertex group')
    else:
        region = coordinates(body)
    low, high = region.min(0), region.max(0)
    height = high[2]-low[2]
    low[2], high[2] = low[2]+height*settings['bottom'], low[2]+height*settings['top']
    if settings['bottom'] or settings['top'] != 1:
        band = region[(region[:,2] >= low[2]) & (region[:,2] <= high[2])]
        if not len(band):
            raise ValueError('Selected height range contains no body vertices')
        low[:2], high[:2] = band[:, :2].min(0), band[:, :2].max(0)
    size = high-low
    if min(size) < 1e-6:
        raise ValueError('Mark a region with width, depth and height')
    points = np.empty((len(mesh.vertices), 3))
    mesh.vertices.foreach_get('co', points.ravel())
    extent = np.ptp(points, axis=0)
    if min(extent) < 1e-6:
        raise ValueError('Use a three-dimensional garment')
    gap = settings['clearance']*height
    target = size*np.array([settings['width'], settings['depth'], settings['length']])+2*gap
    points -= (points.max(0)+points.min(0))/2
    points *= target/extent
    mesh.vertices.foreach_set('co', points.ravel())
    return (low+high)/2


def smooth_curve(z, levels, values):
    """Blend adjacent measurements to avoid sharp ridges around each slice."""
    samples = np.linspace(0, 1, 401)
    values = np.interp(samples, levels, values)
    kernel = np.hanning(41)
    smoothed = np.convolve(np.pad(values, 20, mode='edge'), kernel/kernel.sum(), 'valid')
    return np.interp(z, samples, smoothed)


def fit_shape(mesh, body, kind, settings):
    """Fit in units of body height so a preset works at different scales."""
    points = np.empty((len(mesh.vertices), 3))
    mesh.vertices.foreach_get('co', points.ravel())
    z = points[:, 2].copy()
    gap = settings['clearance']
    if kind == 'trousers':
        trim = settings['trim']
        levels = [trim, .15, .29, .34, .39, .52, .61, .68, .78, .87, .94, 1-trim]
        targets = [.09, .16, .24, .27, .295, .36, .41, .45, .50, .55, .59, .62]
        targets[0] = settings['bottom']
        targets[-1] = settings['top']
    else:
        # The asymmetric hem is wider on one side. Measure above its point.
        levels = [.19, .29, .39, .50, .62, .73, .82, .88, .95]
        targets = np.interp(levels, [0, .39, .62, .88, 1],
                            [settings['bottom'], .645, .735, .815, settings['top']])
    if np.any(np.diff(targets) <= 0):
        raise ValueError('The requested clothing limits cross a joint. Check top and bottom.')

    result = points.copy()
    for side in (-1, 1):
        offsets, scales = [], []
        for level, target in zip(levels, targets):
            leg = kind == 'trousers' and level <= .61
            # Exclude the hands and arms from the torso and hip measurements.
            limit = np.interp(target, [.39, .41, .45, .54, .61, .66, .73, .81],
                              [.15, .125, .119, .108, .079, .071, .078, .068])
            src, radius = section(points, level, side if leg else 0)
            dst, size = section(body, target, side if leg else 0, limit)
            if kind == 'top' and level >= .95:
                dst, size = section(body, target, 0, .045)
            if kind == 'top' and level < .25:
                src[0] = section(points, .29)[0][0]
            ease = settings['leg_width'] if leg else settings['width']
            scale = (size*ease + gap) / radius
            scale[1] *= settings['depth']
            if kind == 'top' and level == .39:
                scale *= 1.08
            if kind == 'top' and level <= .29:
                # Allow the hem to layer over the waistband and hips.
                scale *= (1.10, 1.22) if level < .25 else (1.17, 1.22)
            if leg:
                if .24 <= target <= .295:
                    scale[1] *= 1.14
                # Preserve loose folds around knees and calves.
                scale = np.maximum(scale, .52)
                scale[0] = min(scale[0], abs(dst[0])*.99/radius[0])
            if kind == 'top' and level < .25:
                dst[1] -= .008
            offsets.append(dst-src*scale)
            scales.append(scale)
        mask = points[:, 0]*side >= 0
        for axis in (0, 1):
            scale = smooth_curve(z[mask], levels, np.array(scales)[:, axis])
            offset = smooth_curve(z[mask], levels, np.array(offsets)[:, axis])
            result[mask, axis] = points[mask, axis]*scale + offset
    if kind == 'top':
        result[:, 2] = np.interp(z, [0, *levels, 1], [settings['bottom'], *targets, settings['top']])
    else:
        result[:, 2] = np.interp(z, levels, targets)
    mesh.vertices.foreach_set('co', result.ravel())
    mesh.update()


def combine_clother(body, garment, kind='region', *, group=None, refit=False, **options):
    """Make a separate, editable child of the body. Return the fitted object."""
    if bpy.context.mode != 'OBJECT' or body == garment or any(
            obj.type != 'MESH' for obj in (body, garment)):
        raise ValueError('Choose two distinct mesh objects in Object Mode')
    if kind not in ('trousers', 'top', 'region') or (group and kind != 'region'):
        raise ValueError('Choose trousers, top or region. Use region with vertex groups.')
    if garment.data.shape_keys or garment.modifiers:
        raise ValueError('Use an unmodified garment mesh as the source')
    existing = next((obj for obj in body.children if obj.get('clothing_source') == garment
                     and obj.get('fit_group', '') == (group or '')), None)
    if existing and not refit:
        print('Keeping existing fit:', existing.name)
        return existing
    bottom, top = {'region': (0, 1), 'trousers': (.09, .62), 'top': (.465, .855)}[kind]
    settings = dict(width=1.08, depth=1.08 if kind == 'region' else 1., length=1.,
                    leg_width=1.10, clearance=.005, bottom=bottom, top=top, trim=.022)
    if options.keys() - settings.keys():
        raise ValueError('Unknown fitting option')
    settings.update(options)
    if (not all(np.isfinite(list(settings.values()))) or
            min(settings[k] for k in ('width','leg_width','depth','length')) <= 0
            or settings['clearance'] < 0 or not 0 <= settings['trim'] < .06
            or not 0 <= settings['bottom'] < settings['top'] <= 1):
        raise ValueError('Invalid fitting settings')
    bpy.context.view_layer.update()
    torso, cloth = coordinates(body), coordinates(garment)
    origin = (torso.min(0)+torso.max(0))/2
    origin[2] = torso[:, 2].min()
    height = np.ptp(torso[:, 2])
    length = np.ptp(cloth[:, 2])
    if min(height, length) < 1e-5:
        raise ValueError('Both objects must have positive height')
    cloth -= (cloth.max(0)+cloth.min(0))/2
    cloth[:, 2] -= cloth[:, 2].min()
    cloth /= length
    parent_inverse = body.matrix_world.inverted()
    mesh = garment.data.copy()
    try:
        mesh.vertices.foreach_set('co', cloth.ravel())
        if kind == 'region':
            origin = fit_region(mesh, body, group, settings)
        else:
            if kind == 'trousers' and settings['trim']:
                open_trousers(mesh, settings['trim'])
            fit_shape(mesh, (torso-origin)/height, kind, settings)
            mesh.transform(Matrix.Diagonal((height, height, height*settings['length'], 1)))
        mesh.update()
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise

    if existing:
        old_mesh = existing.data
        fitted = existing
        fitted.data = mesh
        if old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
    else:
        fitted = bpy.data.objects.new(garment.name+' fitted', mesh)
        bpy.context.collection.objects.link(fitted)
        fitted.parent = body
    fitted.matrix_parent_inverse = parent_inverse
    fitted.matrix_world = Matrix.Translation(origin)
    fitted['clothing_source'] = garment
    fitted['fit_settings'] = settings
    fitted['garment_type'] = kind
    fitted['fit_group'] = group or ''
    bpy.context.view_layer.update()
    print('Fitted', fitted.name, 'to', body.name)
    return fitted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--body')
    parser.add_argument('--garment')
    parser.add_argument('--type', choices=['trousers', 'top', 'region'])
    parser.add_argument('--group', help='Body vertex group covered by the garment')
    parser.add_argument('--refit', action='store_true')
    parser.add_argument('--profile', type=Path, help='Garment asset JSON to read')
    parser.add_argument('--save-fit', action='store_true', help='Write settings to --profile')
    for name in ['width', 'depth', 'length', 'leg-width', 'clearance', 'bottom', 'top', 'trim']:
        parser.add_argument('--'+name, type=float)
    argv = sys.argv[1:] if sys.argv[0].endswith('.py') else []
    if '--' in sys.argv:
        argv = sys.argv[sys.argv.index('--')+1:]
    args = parser.parse_args(argv)
    objects = bpy.context.scene.objects
    body = objects.get(args.body) if args.body else bpy.context.active_object
    others = [obj for obj in bpy.context.selected_objects if obj != body]
    garment = others[0] if len(others) == 1 else None
    if args.garment:
        garment = objects.get(args.garment)
    if body is None or garment is None:
        parser.error('Select garment then body, or specify --body and --garment')
    if args.save_fit and not args.profile:
        parser.error('--save-fit requires --profile')
    profile = args.profile
    if profile and not profile.is_absolute():
        profile = Path(__file__).resolve().parents[2]/profile
    data = json.loads(profile.read_text()) if profile else {}
    fits = data.setdefault('clothing_fits', {})
    preset = fits.get(body.name, {})
    kind = args.type or ('region' if args.group else preset.get('type'))
    if not kind:
        name = garment.name.lower()
        if 'trouser' in name or 'pant' in name:
            kind = 'trousers'
        elif 'top' in name or 'shirt' in name:
            kind = 'top'
        else:
            kind = 'region'
    if kind != preset.get('type'):
        preset = {}
    group = args.group or preset.get('group')
    options = preset.get('settings', {}).copy()
    for key in ('width', 'depth', 'length', 'leg_width', 'clearance', 'bottom', 'top', 'trim'):
        if getattr(args, key) is not None:
            options[key] = getattr(args, key)
    result = combine_clother(body, garment, kind, group=group, refit=args.refit, **options)
    if args.save_fit:
        fits[body.name] = {'type':result['garment_type'], 'group':result['fit_group'],
                           'settings':result['fit_settings'].to_dict()}
        with tempfile.TemporaryDirectory(dir=profile.parent) as tmp:
            stage = Path(tmp)/profile.name
            stage.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+'\n')
            stage.replace(profile)


if __name__ == '__main__':
    main()
