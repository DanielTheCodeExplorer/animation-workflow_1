"""Fit hair to an upright character facing -Y. Run in Blender Object Mode.

Select the hair first and the body last, or pass --body and --hair.
Use --style rounded for a full cap shaped by the source silhouette.
Use --style mesh for a complete style. Mark its mounting area with --roots-group
to exclude long strands from sizing. --head-group can identify an unusual head.
Width, depth and height multiply the style dimensions. Offsets are fractions of
head dimensions. Hairline and nape are measured downwards from the crown as
fractions of head height. Volume and clearance use fractions of head width.
Use --curl 0 for a smooth cap. --hollow adds a Boolean to a closed mesh style.
Use --refit to replace a previous result, including its manual mesh edits.
"""

import argparse
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULTS = {
    'style': 'mesh', 'head_group': '', 'roots_group': '',
    'width': 1., 'depth': 1., 'height': 1.,
    'offset_x': 0., 'offset_y': 0., 'offset_z': 0.,
    'volume': .33, 'hairline': .32, 'nape': .79,
    'clearance': .005, 'curl': .15, 'hollow': False,
}


def vertices(obj, group=''):
    """Read world coordinates without changing the original mesh or its pose."""
    points = np.empty((len(obj.data.vertices), 3), dtype=np.float64)
    obj.data.vertices.foreach_get('co', points.ravel())
    if group:
        weights = obj.vertex_groups.get(group)
        if weights is None:
            raise ValueError(f'{obj.name} has no vertex group named {group}')
        indices = [v.index for v in obj.data.vertices
                   if any(g.group == weights.index and g.weight > 0 for g in v.groups)]
        points = points[indices]
    if len(points) < 4 or not np.isfinite(points).all():
        raise ValueError(f'Check the mesh or vertex group on {obj.name}')
    world = np.array(obj.matrix_world)
    return points @ world[:3, :3].T + world[:3, 3]


def head_bounds(points, marked):
    """Find the neck at the narrowest slice below the crown, or use a marked head."""
    if not marked:
        z = points[:, 2]
        height = np.ptp(z)
        slices = []
        for fraction in np.linspace(.105, .225, 61):
            level = z.max() - height*fraction
            band = points[abs(z-level) < height*.005]
            if len(band) >= 8:
                slices.append((np.ptp(band[:, 0]), level))
        if not slices:
            raise ValueError('Cannot locate the neck. Mark the entire head with --head-group.')
        points = points[z >= min(slices)[1]]
    low, high = points.min(0), points.max(0)
    size = high-low
    if min(size) < 1e-6 or (not marked and not .35 < size[0]/size[2] < 1.8):
        raise ValueError('Check the head dimensions or specify --head-group.')
    return low, high


def outline(points):
    """Sample the front silhouette from left temple over the crown to right temple."""
    x, z = points[:, 0], points[:, 2]
    x = (x-(x.min()+x.max())/2)/np.ptp(x)*2
    z = (z-(z.min()+z.max())/2)/np.ptp(z)*2
    angles = np.arctan2(x, z)
    radius = np.hypot(x, z)
    bins = np.linspace(-2., 2., 161)
    distances = np.zeros(len(bins))
    ids = np.rint((angles-bins[0])/(bins[1]-bins[0])).astype(int)
    valid = (ids >= 0) & (ids < len(bins))
    np.maximum.at(distances, ids[valid], radius[valid])
    mask = distances > 0
    if mask.sum() < 5:
        raise ValueError('Too little hair geometry for a rounded cap. Try mesh mode.')
    distances = np.interp(bins, bins[mask], distances[mask])
    smooth = np.convolve(np.pad(distances, 2, mode='edge'), [1, 2, 3, 2, 1], 'valid')/9
    return bins, smooth


def curl_pattern(directions):
    """Scatter rounded clumps over a sphere without a visible seam or pole."""
    index = np.arange(175)+.5
    z = 1-2*index/len(index)
    angle = index*math.pi*(3-math.sqrt(5))
    radius = np.sqrt(1-z*z)
    centers = np.stack((radius*np.sin(angle), radius*np.cos(angle), z), axis=1)
    distance = 1-np.max(directions @ centers.T, axis=-1)
    return np.exp(-distance*92)-.4


def rounded_cap(body, hair_points, low, high, settings):
    """Trace the scalp from inside the head and build a shell with a rounded rim."""
    size = high-low
    center = (high+low)/2
    center[2] = high[2] - .42*size[2]
    tree = BVHTree.FromPolygons(vertices(body).tolist(), [p.vertices[:] for p in body.data.polygons])
    angles, radii = outline(hair_points)
    scale = np.array([settings['width'], settings['depth'], settings['height']])
    gap = settings['clearance']*size[0]
    volume = settings['volume']*size[0]
    n, steps = 144, 64
    phi = np.arange(n)*2*math.pi/n
    front = np.cos(phi)
    # A higher forehead, a lower back and a gentle rise above each ear.
    edge = np.where(front >= 0, .52+(settings['hairline']-.52)*front**2,
                    .52+(settings['nape']-.52)*front**2)
    limit = np.arccos(np.clip((.42-edge)/.47, -.98, .98))
    polar = np.linspace(0., 1., steps+1)[:, None]*limit
    directions = np.stack((np.sin(polar)*np.sin(phi), -np.sin(polar)*front,
                           np.cos(polar)), axis=2)
    distances = np.empty(polar.shape)
    for index in np.ndindex(polar.shape):
        hit = tree.ray_cast(Vector(center), Vector(directions[index]), float(size.max()))
        if hit[0] is None:
            raise ValueError('Scalp ray missed the head. Check the head group or use mesh mode.')
        distances[index] = hit[3]
    inner = distances+gap
    # Smooth the outside independently of the detailed scalp, particularly around ears.
    outer = inner.copy()
    for _ in range(12):
        outer[1:-1] = (outer[:-2]+outer[2:]+2*outer[1:-1])/4
        outer = (np.roll(outer, 1, axis=1)+np.roll(outer, -1, axis=1)+2*outer)/4
    profile = np.interp(np.arctan2(directions[:,:,0], directions[:,:,2]), angles, radii)
    texture = settings['curl']*curl_pattern(directions)
    thickness = volume*(1+1.6*(profile-1)*(1-directions[:,:,1]**2)+texture)
    outer = np.maximum(outer+thickness, inner+volume*.25)
    # Round the last part of the crown into the hairline.
    t = np.linspace(0, 1, steps+1)[:, None]
    fade = np.sqrt(np.maximum(0, 1-np.maximum(0, (t-.64)/.36)**2))
    # Scale the hair volume along each ray while keeping the cavity scalp-shaped.
    bulge = np.linalg.norm(directions*scale, axis=2)
    outside = center + directions*(inner+(outer-inner)*fade*bulge)[:,:,None]
    inside = center + directions*inner[:,:,None]
    outside[-1] = inside[-1]
    verts = [outside[0, 0]]
    faces = []
    rings = list(outside[1:]) + list(inside[-2:0:-1])
    for ring in rings:
        first = len(verts)
        verts.extend(ring)
        for i in range(n):
            a, b = first+i, first+(i+1)%n
            if first == 1:
                faces.append((0, a, b))
            else:
                faces.append((a-n, a, b, b-n))
    last = len(verts)
    verts.append(inside[0, 0])
    for i in range(n):
        faces.append((last, last-n+(i+1)%n, last-n+i))
    mesh = bpy.data.meshes.new('Rounded hair')
    mesh.from_pydata((np.array(verts)-center).tolist(), [], faces)
    mesh.update()
    mesh.polygons.foreach_set('use_smooth', np.ones(len(faces), dtype=bool))
    return mesh, Matrix.Translation(center)


def mesh_fit(hair, roots, low, high, settings):
    """Scale the complete style from its root area, including any hanging lengths."""
    size = high-low
    target = size*np.array([1.12, 1.12, .86])
    scale = target/np.ptp(roots, axis=0)
    scale *= [settings['width'], settings['depth'], settings['height']]
    center = (low+high)/2
    center[2] = high[2]+.1*size[2]-target[2]/2
    source_center = (roots.max(0)+roots.min(0))/2
    transform = Matrix.Diagonal((*scale, 1)) @ Matrix.Translation(-source_center)
    mesh = hair.data.copy()
    mesh.transform(transform @ hair.matrix_world, shape_keys=True)
    mesh.update()
    return mesh, Matrix.Translation(center)


def fit_hair(body, hair, *, refit=False, **options):
    """Create an editable child of the body. Reruns preserve the existing fit."""
    if bpy.context.mode != 'OBJECT' or body == hair or any(o.type != 'MESH' for o in (body, hair)):
        raise ValueError('Choose a body and a separate hair mesh in Object Mode.')
    if options.keys() - DEFAULTS.keys():
        raise ValueError(f'Unknown options: {options.keys()-DEFAULTS.keys()}')
    settings = {**DEFAULTS, **options}
    if settings['style'] not in ('rounded', 'mesh'):
        raise ValueError('Choose rounded or mesh.')
    for key, default in DEFAULTS.items():
        if isinstance(default, float) and not math.isfinite(settings[key]):
            raise ValueError(f'Invalid {key}')
    if min(settings[k] for k in ('width', 'depth', 'height', 'volume')) <= 0:
        raise ValueError('Hair dimensions and volume must be positive.')
    if not 0 < settings['hairline'] < settings['nape'] < 1 or settings['clearance'] < 0:
        raise ValueError('Use 0 < hairline < nape < 1 and nonnegative clearance.')
    if not 0 <= settings['curl'] <= 1:
        raise ValueError('Use a curl strength from 0 to 1.')
    existing = next((o for o in body.children if o.get('hair_source') == hair), None)
    if existing and not refit:
        print('Keeping existing fit:', existing.name)
        return existing
    bpy.context.view_layer.update()
    parent_inverse = body.matrix_world.inverted()
    low, high = head_bounds(vertices(body, settings['head_group']), bool(settings['head_group']))
    roots = vertices(hair, settings['roots_group'])
    if min(np.ptp(roots, axis=0)) < 1e-6:
        raise ValueError('The selected hair must have width, depth and height.')
    if settings['style'] == 'rounded':
        mesh, matrix = rounded_cap(body, roots, low, high, settings)
        if hair.active_material:
            mesh.materials.append(hair.active_material)
    else:
        mesh, matrix = mesh_fit(hair, roots, low, high, settings)
    offset = np.array([settings['offset_'+axis] for axis in 'xyz'])*(high-low)
    matrix.translation += Vector(offset)
    if existing:
        fitted = existing
        previous = fitted.data
        fitted.data = mesh
        if previous.users == 0:
            bpy.data.meshes.remove(previous)
    else:
        fitted = bpy.data.objects.new(hair.name+' fitted', mesh)
        bpy.context.collection.objects.link(fitted)
        fitted.parent = body
    fitted.matrix_parent_inverse = parent_inverse
    fitted.matrix_world = matrix
    cutter = fitted.modifiers.get('Scalp cavity')
    if settings['hollow'] and settings['style'] == 'mesh':
        cutter = cutter or fitted.modifiers.new('Scalp cavity', 'BOOLEAN')
        cutter.operation = 'DIFFERENCE'
        cutter.object = body
    elif cutter:
        fitted.modifiers.remove(cutter)
    fitted['hair_source'] = hair
    fitted['hair_settings'] = settings
    bpy.context.view_layer.update()
    print('Fitted', hair.name, 'to', body.name)
    return fitted


def asset_profile(hair):
    """Use the source model recorded by the animation's component importer."""
    for collection in hair.users_collection:
        metadata = collection.get('asset_metadata')
        if metadata and Path(metadata).is_file():
            return Path(metadata)
        source = collection.get('source_file')
        if source:
            path = Path(source).with_suffix('.json')
            if path.is_file():
                return path
    for path in (ROOT/'assets/parts').glob('*/part.json'):
        data = json.loads(path.read_text())
        if any(collection.get('source_file') in [data.get('model_file'), *data.get('previous_model_files', [])] for collection in hair.users_collection):
            return path
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--body')
    parser.add_argument('--hair')
    parser.add_argument('--profile', type=Path, help='Hair asset JSON, relative to project root')
    parser.add_argument('--save-fit', action='store_true')
    parser.add_argument('--refit', action='store_true', help='Replace the fitted mesh and its manual edits')
    parser.add_argument('--style', choices=('rounded', 'mesh'))
    parser.add_argument('--hollow', action=argparse.BooleanOptionalAction)
    for key, value in DEFAULTS.items():
        if key not in ('hollow', 'style'):
            parser.add_argument('--'+key.replace('_', '-'), type=type(value))
    argv = sys.argv[1:] if sys.argv[0].endswith('.py') else []
    if '--' in sys.argv:
        argv = sys.argv[sys.argv.index('--')+1:]
    args = parser.parse_args(argv)
    objects = bpy.context.scene.objects
    body = objects.get(args.body) if args.body else bpy.context.active_object
    others = [o for o in bpy.context.selected_objects if o != body]
    hair = objects.get(args.hair) if args.hair else (others[0] if len(others)==1 else None)
    if body is None or hair is None:
        parser.error('Select hair then body, or specify --body and --hair')
    profile = ROOT/args.profile if args.profile else asset_profile(hair)
    if args.save_fit and not profile:
        parser.error('Supply the hair asset JSON with --profile to save a fit.')
    data = json.loads(profile.read_text()) if profile else {}
    fits = data.setdefault('hair_fits', {})
    settings = fits.get(body.name, {}).copy()
    settings.update({key:getattr(args, key) for key in DEFAULTS if getattr(args, key) is not None})
    fitted = fit_hair(body, hair, refit=args.refit, **settings)
    if args.save_fit:
        fits[body.name] = fitted['hair_settings'].to_dict()
        with tempfile.TemporaryDirectory(dir=profile.parent) as folder:
            stage = Path(folder)/profile.name
            stage.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+'\n')
            stage.replace(profile)
        print('Saved hair settings to', profile)


if __name__ == '__main__':
    main()
