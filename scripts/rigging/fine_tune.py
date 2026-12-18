"""Apply an asset's saved rest joints or refit a Mixamo character's hands."""

import argparse
import json
from pathlib import Path
import sys

import bpy

# Both Blender's -P option and the project MCP runner supply __file__.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.rigging.helpers.finger_fit import DIGITS, bind_hands, place_hands
    from scripts.rigging.helpers.fit_profile import apply_fit, asset_path, find_rig
    from scripts.rigging.helpers.fit_comparison_body import body_weights
finally:
    sys.path.pop(0)


def body_mesh(rig):
    """Identify a skinned body by its forearm groups, excluding accessories."""
    bodies = []
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH':
            continue
        bound = obj.parent == rig or any(m.type == 'ARMATURE' and m.object == rig
                                         for m in obj.modifiers)
        if bound and all('mixamorig:'+s+'ForeArm' in obj.vertex_groups for s in ('Left','Right')):
            bodies.append(obj)
    if len(bodies) != 1:
        raise ValueError(f'{rig.name} needs one body mesh with forearm weights')
    return bodies[0]


def validate(rig, mesh):
    bones = rig.data.bones
    for side in ('Left','Right'):
        prefix = 'mixamorig:'+side
        for digit in (*DIGITS, 'Thumb'):
            names = [prefix+'ForeArm', prefix+'Hand']
            names += [prefix+'Hand'+digit+str(i) for i in range(1,5)]
            for parent, child in zip(names, names[1:]):
                joint = bones.get(child)
                upstream = joint.parent if joint else None
                if upstream and upstream.name == 'link.'+child and not upstream.use_deform:
                    upstream = upstream.parent
                if not upstream or upstream.name != parent:
                    raise ValueError(f'Expected {parent} to parent {child}')
    deform = {g.index for g in mesh.vertex_groups if g.name in bones and bones[g.name].use_deform}
    if any(not any(g.group in deform and g.weight > 0 for g in v.groups) for v in mesh.data.vertices):
        raise ValueError(f'{mesh.name} has vertices without deform weights')


def repair_rig(rig, split_fingers=False, refit=False):
    if rig.data.users > 1:
        raise ValueError(f'{rig.name} shares its skeleton. Make the armature single-user first.')
    mesh = body_mesh(rig)
    validate(rig, mesh)
    fits = bind_hands(mesh, rig, split_fingers, refit)
    modifier = next((m for m in mesh.modifiers if m.type == 'ARMATURE' and m.object == rig), None)
    if modifier is None:
        modifier = mesh.modifiers.new('Character rig', 'ARMATURE')
        modifier.object = rig
    modifier.show_viewport = True
    modifier.use_vertex_groups = True
    rig.data.pose_position = 'POSE'
    bpy.ops.object.select_all(action='DESELECT')
    rig.hide_set(False)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        bones = rig.data.edit_bones
        if fits:
            chains = ['mixamorig:'+side+'Hand' for side in ('Left','Right')]
            hand_bones = {prefix for prefix in chains}
            hand_bones.update(prefix+digit+str(i) for prefix in chains
                              for digit in (*DIGITS, 'Thumb') for i in range(1,5))
            for bone in bones:
                if bone.name in hand_bones:
                    bone.use_connect = False
            place_hands(bones, fits)
            # Offset knuckles can have short non-deforming links to the palm.
            for bone in bones:
                if bone.name in hand_bones:
                    if bone.parent.name == 'link.'+bone.name:
                        bone.parent.tail = bone.head
                        bone.use_connect = True
                    elif bone.name.endswith('1'):
                        bone.use_connect = (bone.head-bone.parent.tail).length < 1e-6
                    else:
                        bone.use_connect = True
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    rig.show_in_front = True
    bpy.context.view_layer.update()
    validate(rig, mesh)
    print(f'{rig.name} — {len(rig.data.bones)} bones, both hands fitted')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--asset', nargs='?', const='', metavar='JSON',
                        help='Use the open asset JSON or provide a path')
    parser.add_argument('--reweight', action='store_true',
                        help='Rebuild body weights on a standing humanoid after applying its fit')
    parser.add_argument('--rig', action='append', help='Armature object name. Repeat for multiple rigs.')
    parser.add_argument('--split-fingers', action='store_true',
                        help='Rebuild fused fingertips on hands with a separate thumb.')
    parser.add_argument('--refit', action='store_true',
                        help='Recalculate hand joints and weights after reshaping a fitted body.')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
    objects = bpy.context.scene.objects
    if args.asset is not None:
        if args.split_fingers or args.refit or len(args.rig or []) > 1:
            parser.error('Apply one asset at a time. Run automatic hand fitting separately.')
        path = asset_path(args.asset)
        data = json.loads(path.read_text())
        if 'skeleton' not in data:
            parser.error('Run capture_fit.py first')
        rigs = [find_rig(data, args.rig[0] if args.rig else None)]
    elif args.reweight:
        parser.error('--reweight requires --asset')
    elif args.rig:
        rigs = [objects[name] for name in dict.fromkeys(args.rig)]
    else:
        rigs = [o for o in objects if o.type == 'ARMATURE' and o.name.startswith('cel-shaded-')]
    if not rigs or any(o.type != 'ARMATURE' for o in rigs):
        raise ValueError('Open the comparison or specify an armature with --rig')
    if args.save and not bpy.data.filepath:
        raise ValueError('Save the Blender project to a file first')
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    if args.asset is not None:
        rig = rigs[0]
        if args.reweight:
            mesh = body_mesh(rig)
            validate(rig, mesh)
        apply_fit(rig, data['skeleton'])
        if args.reweight:
            body_weights(rig, mesh)
    else:
        for rig in rigs:
            repair_rig(rig, args.split_fingers, args.refit)
    for rig in rigs:
        rig.select_set(True)
    bpy.context.view_layer.objects.active = rigs[0]
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='DESELECT')
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath, check_existing=False)


if __name__ == '__main__':
    main()
