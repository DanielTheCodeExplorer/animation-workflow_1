"""Load/capture any prepared character using only its bundle profile.

No source adapter, vendor bone convention or character-name whitelist belongs
here. Original imports are needed only by the separate preparation stage.
"""

import argparse
import copy
import hashlib
from pathlib import Path
import sys

from .profiles import read_profile, validate_profile, validate_id, write_profile
from .scene import (Character, character_objects, resolve_parts, remove_character,
                    apply_transform, apply_skeleton, capture_profile, frame_character)


def load_character(profile_path, height=None, location=None, instance_id=None):
    import bpy
    path = Path(profile_path).resolve()
    profile = read_profile(path)
    if height is not None:
        profile['height'] = height
    if location is not None:
        profile['object']['location'] = list(location)
    validate_profile(profile)
    instance_id = validate_id(instance_id or profile['character_id'])
    asset = profile['asset']
    filepath = (path.parent/asset['file']).resolve()
    if not filepath.is_file():
        raise FileNotFoundError(f'Character asset is missing: {filepath}')
    if hashlib.sha256(filepath.read_bytes()).hexdigest() != asset['sha256']:
        raise ValueError('Asset checksum does not match the profile; rebuild/save the pair together')
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    with bpy.data.libraries.load(str(filepath), link=False) as (available, requested):
        if asset['collection'] not in available.collections:
            raise ValueError('Designated character collection is missing from the asset')
        requested.collections = [asset['collection']]
    collection = requested.collections[0]
    try:
        # Check the complete object mapping before replacing an existing instance.
        root, rig = character_objects(collection, profile)
        parts = resolve_parts(collection, profile)
        remove_character(instance_id)
        bpy.context.scene.collection.children.link(collection)
        collection['character_id'] = profile['character_id']
        collection['character_instance_id'] = instance_id
        root.name, rig.name = f'{instance_id}.root', f'{instance_id}.rig'
        root['character_profile'] = str(path)
        root['character_instance_id'] = instance_id
        root['character_height'] = profile['height']
        apply_transform(root, profile['object'])
        ratio = profile['height']/asset['base_height']
        root.scale = [a*b*ratio for a,b in zip(asset['root_scale'], profile['object']['scale'])]
        apply_transform(rig, profile['rig_transform'])
        apply_skeleton(rig, profile['skeleton'])
        for bone in rig.pose.bones:
            if bone.name in profile['pose']:
                apply_transform(bone, profile['pose'][bone.name])
        for name, objects in parts.items():
            visible = profile['components'][name]['visible']
            for obj in objects:
                obj.hide_set(not visible)
                obj.hide_render = not visible
        bpy.context.view_layer.update()
        for obj in list(bpy.context.selected_objects):
            obj.select_set(False)
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        print(f"Loaded {profile['display_name']} as {instance_id} from {path}")
        return Character(profile['character_id'], root, rig, collection, parts, instance_id)
    except Exception:
        objects = list(collection.all_objects)
        for item in [collection, *collection.children_recursive]:
            bpy.data.collections.remove(item)
        for obj in objects:
            if not obj.users_scene:
                bpy.data.objects.remove(obj, do_unlink=True)
        raise


def save_current_profile(profile_path, instance_id=None):
    """Explicitly save one loaded instance's static state to its profile."""
    import bpy
    path = Path(profile_path).resolve()
    profile = read_profile(path)
    matches = [obj for obj in bpy.context.scene.objects if obj.get('character_profile') == str(path)
               and (instance_id is None or obj.get('character_instance_id') == instance_id)]
    if len(matches) != 1:
        raise ValueError('Expected one matching instance; use --instance when several are loaded')
    root = matches[0]
    collection = next(c for c in root.users_collection if c.get('character_instance_id') == root['character_instance_id'])
    write_profile(path, capture_profile(collection, profile))
    print(f'Saved static character state to {path}')


def run_profile_cli(profile_path, script_file=None):
    parser = argparse.ArgumentParser(description='Load a character bundle profile')
    parser.add_argument('--height', type=float)
    parser.add_argument('--location', type=float, nargs=3)
    parser.add_argument('--instance', help='Stable scene instance ID; defaults to character_id')
    argv = sys.argv[1:] if script_file and Path(sys.argv[0]).resolve() == Path(script_file).resolve() else []
    args = parser.parse_args(argv)
    character = load_character(profile_path, height=args.height, location=args.location, instance_id=args.instance)
    frame_character(character)
    return character
