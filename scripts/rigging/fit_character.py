"""Batch rig GLB characters in background Blender. See scripts/README.md."""

import argparse
import json
import os
import subprocess
import shutil
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.rigging.helpers import standing
from scripts.rigging.helpers.finger_fit import bind_hands, place_hands
from scripts.rigging.helpers.fit_profile import apply_fit, capture, metadata_for, select


def import_body(source, height, collection):
    bpy.ops.import_scene.gltf(filepath=str(source))
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    if not meshes or any(o.type == 'ARMATURE' for o in bpy.context.scene.objects):
        raise ValueError('Use an unrigged GLB with at least one mesh')
    bpy.ops.object.select_all(action='DESELECT')
    for obj in meshes:
        obj.select_set(True)
        world = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = world
    body = meshes[0]
    bpy.context.view_layer.objects.active = body
    if len(meshes) > 1:
        bpy.ops.object.join()
    bpy.context.view_layer.update()
    corners = [body.matrix_world @ Vector(v) for v in body.bound_box]
    center, size = standing.bounds(corners)
    if size.z <= 0 or height <= 0:
        raise ValueError('Model and target height must be positive')
    scale = height / size.z
    transform = Matrix.Translation((0, 0, height/2)) @ Matrix.Scale(scale, 4)
    body.data.transform(transform @ Matrix.Translation(-center) @ body.matrix_world)
    body.matrix_world = Matrix.Identity(4)
    for owner in list(body.users_collection):
        owner.objects.unlink(body)
    collection.objects.link(body)
    for obj in list(bpy.context.scene.objects):
        if obj != body:
            bpy.data.objects.remove(obj, do_unlink=True)
    body.name = collection.name
    body.data.name = collection.name+'-mesh'
    body['source_file'] = source.name
    bpy.context.view_layer.update()
    return body


def custom_chains(body, layout):
    """Convert joint coordinates in a unit bounding box to mesh space."""
    low = Vector(body.bound_box[0])
    size = Vector(body.bound_box[6]) - low
    chains = []
    for chain in layout['chains']:
        points = [low + Vector(p)*size for p in chain['points']]
        chains.append((chain.get('parent'), chain['bones'], points))
    return chains


def edit_chains(rig, chains, prefix):
    select(rig)
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        bones = rig.data.edit_bones
        for parent, names, points in chains:
            if not names or len(names)+1 != len(points):
                raise ValueError('Each chain requires one more point than bones')
            previous = bones[prefix+parent] if parent else None
            for name, start, end in zip(names, points, points[1:]):
                if prefix+name in bones or (start-end).length < 1e-6:
                    raise ValueError(f'Duplicate or zero-length bone {name}')
                bone = bones.new(prefix+name)
                bone.head, bone.tail = start, end
                bone.parent = previous
                previous = bone
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')


def fit_digits(body, rig, regions):
    # Mark the measured forearms for the existing hand fitter. The rest of
    # the body receives Blender heat weights after the geometry is complete.
    hips = body.vertex_groups.new(name='mixamorig:Hips')
    hips.add(list(range(len(body.data.vertices))), 1, 'REPLACE')
    for side, indices in regions.items():
        hips.remove(indices)
        group = body.vertex_groups.new(name='mixamorig:'+side+'ForeArm')
        group.add(indices, 1, 'REPLACE')
    fits = bind_hands(body, rig, allow_split=True)
    select(rig)
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        place_hands(rig.data.edit_bones, fits)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    fixed = {}
    names = [g.name for g in body.vertex_groups]
    for vertex in body.data.vertices:
        weights = {names[g.group]:g.weight for g in vertex.groups if g.weight > 0}
        if any('Hand' in name for name in weights):
            fixed[vertex.index] = weights
    body.vertex_groups.clear()
    return fixed


def connect(rig):
    """Bridge offset branches without collapsing hips, shoulders or knuckles."""
    select(rig)
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        bones = rig.data.edit_bones
        for bone in list(bones):
            parent = bone.parent
            if parent is None:
                continue
            if (bone.head-parent.tail).length > 1e-6:
                link = bones.new('link.'+bone.name)
                link.head, link.tail = parent.tail, bone.head
                link.parent = parent
                link.use_deform = False
                link.use_connect = True
                bone.parent = link
            bone.use_connect = True
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    if sum(b.parent is None for b in rig.data.bones) != 1:
        raise ValueError('Supply one root chain and attach all other chains to it')
    if any(b.parent and not b.use_connect for b in rig.data.bones):
        raise ValueError('Disconnected skeleton')


def bind_body(body, rig, fixed):
    select(rig, body)
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    modifier = next(m for m in body.modifiers if m.type == 'ARMATURE' and m.object == rig)
    modifier.use_deform_preserve_volume = True
    groups = body.vertex_groups
    for index, weights in fixed.items():
        for group in [g.group for g in body.data.vertices[index].groups]:
            groups[group].remove([index])
        for name, weight in weights.items():
            groups[name].add([index], weight, 'REPLACE')
    deform = {b.name for b in rig.data.bones if b.use_deform}
    active = set()
    for v in body.data.vertices:
        weights = [(groups[g.group], g.weight) for g in v.groups
                   if g.weight > 0 and groups[g.group].name in deform]
        total = sum(w for _, w in weights)
        if not total:
            raise ValueError(f'Unweighted vertex {v.index}. Check the skeleton inside the mesh.')
        for group, weight in weights:
            active.add(group.name)
            if abs(total-1) > 1e-5:
                group.add([v.index], weight/total, 'REPLACE')
    if deform-active:
        raise ValueError(f'Bones without weights: {sorted(deform-active)}')
    print(f'{body.name} — {len(deform)} deform bones, {len(rig.data.bones)} total, '
          f'{len(body.data.vertices)} vertices weighted', flush=True)


def measure(spec, directory):
    """Create a temporary skeleton from the mesh before calculating body weights."""
    if not bpy.app.background:
        raise RuntimeError('Use background Blender to measure a GLB')
    name = spec['name']
    if not name or Path(name).name != name or len(name.encode()) > 55:
        raise ValueError('Use a short, unique character name')
    source = (directory/spec['mesh']).resolve(strict=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = name
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    body = import_body(source, spec['height'], collection)
    rig = bpy.data.objects.new(name+'-rig', bpy.data.armatures.new(name+'-bones'))
    collection.objects.link(rig)
    rig.show_in_front = True
    rig.data.display_type = 'STICK'
    if spec['skeleton'] == 'standing':
        chains, regions = standing.locate(body)
        edit_chains(rig, chains, 'mixamorig:')
        fixed = fit_digits(body, rig, regions)
    else:
        layout = json.loads((directory/spec['skeleton']).read_text())
        edit_chains(rig, custom_chains(body, layout), '')
        fixed = {}
    connect(rig)
    return body, rig, fixed


def build(spec, directory, profile=None):
    body, rig, fixed = measure(spec, directory)
    if profile:
        scale = spec['height'] / profile.get('height_m', spec['height'])
        apply_fit(rig, profile, scale)
    bind_body(body, rig, fixed)
    select(rig)
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='DESELECT')
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            view = area.spaces.active.region_3d
            view.view_location = (0, 0, spec['height']/2)
            view.view_rotation = Vector((.18,-1,.1)).to_track_quat('Z','Y')
            view.view_distance = max(body.dimensions)*2
            view.view_perspective = 'ORTHO'
    return rig


def saved_fit(spec, directory, previous):
    """An explicit profile wins, then an existing output, then the source GLB."""
    if 'profile' in spec:
        data = json.loads((directory/spec['profile']).read_text())
    elif 'skeleton' in previous:
        data = previous
    else:
        path = metadata_for((directory/spec['mesh']).resolve())
        data = json.loads(path.read_text()) if path else {}
        if 'skeleton' not in data:
            return None
    profile = data['skeleton'].copy()
    profile.setdefault('height_m', data.get('height_m', spec['height']))
    return profile


def copy_new(source, destination):
    with destination.open('xb') as output, source.open('rb') as input_file:
        shutil.copyfileobj(input_file, output)


def main():
    if not bpy.app.background:
        raise RuntimeError('Use background Blender for building assets')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch', type=Path)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    directory = args.batch.resolve().parent
    specs = json.loads(args.batch.read_text())
    outputs = [(directory/item['output']).resolve() for item in specs]
    if not specs or len(set(outputs)) != len(specs):
        raise ValueError('Supply a batch with distinct output paths')
    for path in outputs:
        if path.suffix != '.blend' or (path.exists() and not args.overwrite):
            raise ValueError(f'Choose a new .blend path or use --overwrite: {path}')
    for spec, path in zip(specs, outputs):
        if 'profile' in spec:
            metadata_path = (directory/spec['profile']).resolve()
        else:
            metadata_path = ROOT/'assets/characters'/spec['name'].replace('-', '_')/'character.json'
        preview_path = metadata_path.parent/'character.png'
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        if not args.overwrite and any(p.exists() for p in (metadata_path, preview_path)):
            raise FileExistsError('Asset metadata or preview exists. Use a fresh asset folder.')
        previous = json.loads(metadata_path.read_text()) if metadata_path.exists() else {}
        if previous and (metadata_path.parent/previous['model_file']).resolve() != path:
            raise ValueError(f'Asset JSON belongs to another model: {metadata_path}')
        rig = build(spec, directory, saved_fit(spec, directory, previous))
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp)/path.name
            bpy.ops.wm.save_as_mainfile(filepath=str(staged), check_existing=False)
            result = subprocess.run(
                [bpy.app.binary_path, '-b', '--factory-startup', '-t', '4',
                 '--python-exit-code', '1', '-P', str(ROOT/'generate_character/preview.py'),
                 '--', str(staged), str(Path(tmp)/'preview.png'), '--collection', spec['name']],
                capture_output=True, text=True, timeout=90,
            )
            if result.returncode or not (Path(tmp)/'preview.png').is_file():
                raise RuntimeError('Preview failed. '+result.stdout[-1500:]+result.stderr[-1000:])
            metadata = {
                'schema_version': 1, 'asset_id': path.parent.name, 'name': spec['name'],
                'description': 'Rigged character with weighted body geometry.',
                'limitations': ['Review joint placement and deformation in the intended animations.'],
                **previous,
                'model_file': str(path), 'preview_file': preview_path.name, 'type': 'character',
                'format': 'Blender', 'asset': {'file': str(path), 'collection': spec['name']},
                'source_model': str((directory/spec['mesh']).resolve()),
                'height_m': spec['height'],
                'rig': {'has_skeleton': True, 'has_animations': False,
                        'bones': len(rig.data.bones),
                        'deform_bones': sum(b.use_deform for b in rig.data.bones)},
                'skeleton': capture(rig),
            }
            (Path(tmp)/metadata_path.name).write_text(json.dumps(metadata,indent=2)+'\n')
            if args.overwrite:
                staged.replace(path)
                shutil.copy2(Path(tmp)/metadata_path.name, metadata_path)
                shutil.copy2(Path(tmp)/'preview.png', preview_path)
            else:
                os.link(staged, path)
                copy_new(Path(tmp)/metadata_path.name, metadata_path)
                copy_new(Path(tmp)/'preview.png', preview_path)
        print('Saved', path, flush=True)


if __name__ == '__main__':
    main()
