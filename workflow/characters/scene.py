"""Blender scene operations shared by all character types.

Only stable identifiers from profile data are used here. Source naming rules
and anatomical assumptions belong to adapters, never to scene operations.
"""

import copy
from dataclasses import dataclass, field
from typing import Any

from .profiles import validate_profile


@dataclass
class Character:
    character_id: str
    root: Any
    rig: Any
    collection: Any
    parts: dict = field(default_factory=dict)
    instance_id: str = ''


def character_objects(collection, profile):
    """Resolve designated root/rig by stable asset IDs, unaffected by renames."""
    objects = {obj.get('character_object_id'): obj for obj in collection.all_objects}
    root = objects.get(profile['asset']['root'])
    rig = objects.get(profile['asset']['rig'])
    if root is None or rig is None or rig.type != 'ARMATURE':
        raise ValueError('Asset is missing its designated root or armature')
    return root, rig


def resolve_parts(collection, profile):
    objects = {obj.get('character_object_id'): obj for obj in collection.all_objects}
    parts = {}
    for name, settings in profile['components'].items():
        try:
            parts[name] = tuple(objects[key] for key in settings['objects'])
        except KeyError as error:
            raise ValueError(f'Component {name} references missing asset object {error}') from error
    return parts


def remove_character(instance_id):
    """Remove one owned instance in the active scene; leave all others alone."""
    import bpy
    collections = [c for c in bpy.context.scene.collection.children_recursive
                   if c.get('character_instance_id') == instance_id]
    for collection in collections:
        children = list(collection.children_recursive)
        objects = list(collection.all_objects)
        data = {o.data for o in objects if o.data is not None}
        materials = {m for o in objects if o.type == 'MESH' for m in o.data.materials if m}
        for obj in objects:
            bpy.data.objects.remove(obj, do_unlink=True)
        for item in [collection, *children]:
            bpy.data.collections.remove(item)
        for blocks in (data, materials):
            unused = [item for item in blocks if item.users == 0]
            if unused:
                bpy.data.batch_remove(ids=unused)


def world_bounds(objects):
    from mathutils import Vector
    points = [o.matrix_world @ Vector(v) for o in objects for v in o.bound_box]
    if not points:
        raise ValueError('Character has no body geometry')
    return (Vector(tuple(min(p[a] for p in points) for a in range(3))),
            Vector(tuple(max(p[a] for p in points) for a in range(3))))


def frame_character(character):
    import bpy
    lower, upper = world_bounds([o for parts in character.parts.values() for o in parts])
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D' and area.spaces.active.region_3d:
                area.spaces.active.region_3d.view_location = (lower + upper) / 2
                area.spaces.active.region_3d.view_distance = max(upper - lower) * 1.8


def capture_transform(target):
    """Convert an object's or pose bone's local transform into JSON-ready lists."""
    mode = target.rotation_mode
    rotation = (target.rotation_quaternion if mode == 'QUATERNION' else
                target.rotation_axis_angle if mode == 'AXIS_ANGLE' else target.rotation_euler)
    return dict(location=list(target.location), rotation_mode=mode, rotation=list(rotation), scale=list(target.scale))

def apply_transform(target, values):
    """Restore local transforms using the matching Blender rotation property."""
    target.location = values['location']
    target.scale = values['scale']
    target.rotation_mode = values['rotation_mode']
    attribute = ('rotation_quaternion' if target.rotation_mode == 'QUATERNION' else
                 'rotation_axis_angle' if target.rotation_mode == 'AXIS_ANGLE' else 'rotation_euler')
    setattr(target, attribute, values['rotation'])

def capture_skeleton(rig):
    """Capture the resting bone layout, independently of the current pose.

    Coordinates are in armature-local units, before the rig/root transforms.
    Edit Mode exposes live editable bones; other modes expose saved rest bones.
    """
    import bpy
    editing = rig.mode == 'EDIT'
    result = {}
    for bone in rig.data.edit_bones if editing else rig.data.bones:
        result[bone.name] = dict(
            head=list(bone.head if editing else bone.head_local),
            tail=list(bone.tail if editing else bone.tail_local),
            roll=float(bone.roll if editing else bpy.types.Bone.AxisRollFromMatrix(bone.matrix_local.to_3x3())[1]),
            parent=bone.parent.name if bone.parent else None,
            connected=bool(bone.use_connect), deform=bool(bone.use_deform),
        )
    return dict(space='armature_local', bones=result)

def capture_profile(collection, profile):
    """Copy a profile and replace its editable state with the Blender state.

    Asset paths, checksums and metadata are retained. Mesh vertices, materials
    and animation keyframes are not captured by this settings-only operation.
    """
    root, rig = character_objects(collection, profile)
    result = copy.deepcopy(profile)
    result['height'] = float(root.get('character_height', profile['height']))
    result['object'] = capture_transform(root)
    # Strip the asset's original scale and height multiplier back out. JSON
    # stores only the user's extra scale, otherwise reloading would apply both twice.
    ratio = result['height'] / profile['asset']['base_height']
    result['object']['scale'] = [v / (base * ratio) for v,base in zip(root.scale, profile['asset']['root_scale'])]
    result['rig_transform'] = capture_transform(rig)
    result['skeleton'] = capture_skeleton(rig)
    # A removed rest bone must not leave a dangling entry in the saved pose.
    result['pose'] = {bone.name: capture_transform(bone) for bone in rig.pose.bones
                      if bone.name in result['skeleton']['bones']}
    for name, objects in resolve_parts(collection, profile).items():
        result['components'][name]['visible'] = any(
            not obj.hide_get() and not obj.hide_viewport and not obj.hide_render
            and not any(c.hide_viewport or c.hide_render for c in obj.users_collection)
            for obj in objects)
    result.setdefault('metadata', {})['bones'] = len(result['skeleton']['bones'])
    return validate_profile(result)

def apply_skeleton(rig, skeleton):
    """Restore rest bones in Edit Mode; pose offsets are applied separately."""
    import bpy
    current = capture_skeleton(rig)['bones']
    definitions = skeleton['bones']
    # Avoid rebuilding the bind skeleton when the saved layout is unchanged.
    if current == definitions:
        return
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        for bone in list(rig.data.edit_bones):
            if bone.name not in definitions:
                rig.data.edit_bones.remove(bone)
        for name, values in definitions.items():
            bone = rig.data.edit_bones.get(name)
            if bone is None:
                bone = rig.data.edit_bones.new(name)
            # Temporarily detach bones so their old parents cannot move their
            # endpoints while the new coordinates are being assigned.
            bone.use_connect = False
            bone.parent = None
            bone.head, bone.tail, bone.roll = values['head'], values['tail'], values['roll']
            bone.use_deform = values.get('deform', True)
        # Connect parents first, so arbitrary JSON key order cannot shift children.
        pending = set(definitions)
        while pending:
            ready = [name for name in pending if definitions[name]['parent'] not in pending]
            for name in ready:
                values = definitions[name]
                bone = rig.data.edit_bones[name]
                if values['parent'] is not None:
                    bone.parent = rig.data.edit_bones[values['parent']]
                    bone.use_connect = values.get('connected', False)
                pending.remove(name)
    finally:
        # Leave the rig in Object Mode even if a bone assignment fails.
        bpy.ops.object.mode_set(mode='OBJECT')
