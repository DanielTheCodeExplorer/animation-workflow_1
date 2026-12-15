"""Prepare any supported source into a reusable character bundle.

Source JSON chooses an importer. Adding a character using an existing importer
requires data only; supporting a new source convention requires a new adapter.
"""

import hashlib
import importlib
import json
import math
from pathlib import Path

from .profiles import SCHEMA_VERSION, validate_id, write_profile
from .scene import capture_skeleton, capture_transform, world_bounds, remove_character

ADAPTERS = {'fbx': '.adapters.fbx', 'blend': '.adapters.blend', 'mixamo_bot': '.adapters.mixamo_bot'}


def read_source(path):
    path = Path(path).resolve()
    source = json.loads(path.read_text())
    validate_id(source['character_id'])
    if source['adapter'] not in ADAPTERS:
        raise ValueError(f"Unknown source adapter: {source['adapter']}. Choose {', '.join(ADAPTERS)}")
    source['file'] = str((path.parent / source['file']).resolve())
    if not Path(source['file']).is_file():
        raise FileNotFoundError(source['file'])
    source.setdefault('display_name', source['character_id'])
    height = source.get('height', 1.8)
    if isinstance(height, bool) or not isinstance(height, (int,float)) or not math.isfinite(height) or height <= 0:
        raise ValueError('Source height must be positive and finite')
    return source


def prepare_character(source):
    import bpy
    from mathutils import Matrix, Vector
    module = importlib.import_module(ADAPTERS[source['adapter']], package=__package__)
    character = module.import_source(source)
    try:
        members = set(character.collection.all_objects)
        lower, upper = world_bounds([o for group in character.parts.values() for o in group])
        height = source.get('height', 1.8)
        if upper.z - lower.z <= 0:
            raise ValueError('Source geometry has zero height')
        root = bpy.data.objects.new(source['character_id'] + '.root', None)
        character.collection.objects.link(root)
        offset = Matrix.Translation(Vector((-(lower.x+upper.x)/2, -(lower.y+upper.y)/2, -lower.z)))
        for obj in members:
            if obj.parent not in members:
                matrix = obj.matrix_world.copy()
                obj.parent = root
                obj.matrix_world = offset @ matrix
        root.scale = (height/(upper.z-lower.z),)*3
        root['character_height'] = height
        root['character_role'] = 'root'
        character.root = root
        character.instance_id = source['character_id']
        character.collection['character_id'] = source['character_id']
        character.collection['character_instance_id'] = character.instance_id
        for obj in character.collection.all_objects:
            obj['character_object_id'] = obj.name
        for group, objects in character.parts.items():
            for obj in objects:
                obj['character_component'] = group
        bpy.context.view_layer.update()
        return character
    except Exception:
        character.collection['character_instance_id'] = source['character_id']
        remove_character(source['character_id'])
        raise


def write_bundle(character, folder, display_name, height=1.8, roles=None, profile=None):
    """Write an asset and profile, retaining supplied configuration during migration."""
    import bpy
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    asset_path = folder / 'asset.blend'
    character.collection['character_id'] = character.character_id
    for obj in character.collection.all_objects:
        if not obj.get('character_object_id'):
            obj['character_object_id'] = obj.name
    meshes = {o for parts in character.parts.values() for o in parts}
    for obj in meshes:
        for material in obj.data.materials:
            if material and material.node_tree:
                for node in material.node_tree.nodes:
                    if node.type == 'TEX_IMAGE' and node.image and node.image.filepath and not node.image.packed_file:
                        node.image.pack()
    character.collection.asset_mark()
    bpy.data.libraries.write(str(asset_path), {character.collection}, path_remap='RELATIVE', fake_user=False, compress=True)
    if profile is None:
        profile = dict(schema_version=SCHEMA_VERSION, character_id=character.character_id,
                       display_name=display_name, height=height,
                       object=dict(location=[0,0,0], rotation_mode='XYZ', rotation=[0,0,0], scale=[1,1,1]),
                       rig_transform=capture_transform(character.rig), skeleton=capture_skeleton(character.rig),
                       pose={b.name:capture_transform(b) for b in character.rig.pose.bones},
                       components={key:dict(visible=True, objects=[o['character_object_id'] for o in objects])
                                   for key,objects in character.parts.items()}, roles=roles or {},
                       metadata=dict(regions=len(character.parts), meshes=len(meshes), bones=len(character.rig.data.bones),
                                     vertices=sum(len(o.data.vertices) for o in meshes), blender_version=bpy.app.version_string),
                       asset=dict(base_height=height, root_scale=list(character.root.scale)))
    profile['schema_version'] = SCHEMA_VERSION
    profile.setdefault('roles', roles or {})
    profile['asset'].update(file='asset.blend', collection=character.collection.name,
                            root=character.root['character_object_id'], rig=character.rig['character_object_id'],
                            sha256=hashlib.sha256(asset_path.read_bytes()).hexdigest())
    write_profile(folder/'profile.json', profile)
    return profile


def bake_character(source_path, destination=None, force=False):
    path = Path(source_path).resolve()
    source = read_source(path)
    folder = Path(destination).resolve() if destination else path.parent
    if not force and any((folder/name).exists() for name in ('asset.blend','profile.json')):
        raise FileExistsError('Bundle already exists; --force replaces its asset and profile')
    remove_character(source['character_id'])
    character = prepare_character(source)
    try:
        return write_bundle(character, folder, source['display_name'], source.get('height',1.8), source.get('roles',{}))
    finally:
        remove_character(character.instance_id)
