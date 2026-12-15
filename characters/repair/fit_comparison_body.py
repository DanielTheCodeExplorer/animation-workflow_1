"""Fit the body landmarks of the two cel-shaded comparison meshes.

Run inside Blender. The hand fitter handles other meshes separately.
These coordinates are in armature space, measured from the 1.9 m meshes.
"""

import argparse
import sys

import bpy
from mathutils import Vector


# Central joints and joint centers for one side. The bodies are symmetric.
FEMALE = {
    'Hips': (0,.020,1.005), 'Spine': (0,.004,1.105),
    'Spine1': (0,-.006,1.23), 'Spine2': (0,-.009,1.36),
    'Neck': (0,.002,1.548), 'Head': (0,-.021,1.632),
    'HeadTop_End': (0,.009,1.847),
    'Shoulder': (.042,.005,1.461), 'Arm': (.145,-.007,1.454),
    'ForeArm': (.194,-.013,1.195), 'UpLeg': (.097,.009,.966),
    'Leg': (.130,.006,.584), 'Foot': (.172,.066,.137),
    'ToeBase': (.181,-.077,.032), 'Toe_End': (.183,-.124,.023),
}
MALE = {
    'Hips': (0,.025,1.029), 'Spine': (0,.025,1.145),
    'Spine1': (0,.023,1.273), 'Spine2': (0,.033,1.414),
    'Neck': (0,.062,1.625), 'Head': (0,.035,1.701),
    'HeadTop_End': (0,.013,1.852),
    'Shoulder': (.059,.076,1.541), 'Arm': (.224,.067,1.52),
    'ForeArm': (.258,.058,1.228), 'UpLeg': (.108,.032,.976),
    'Leg': (.137,.014,.569), 'Foot': (.173,.063,.144),
    'ToeBase': (.199,-.112,.038), 'Toe_End': (.209,-.163,.024),
}
CENTER = ('Hips','Spine','Spine1','Spine2','Neck','Head','HeadTop_End')
ARM = ('Shoulder','Arm','ForeArm','Hand')
LEG = ('UpLeg','Leg','Foot','ToeBase','Toe_End')


def select(rig, mesh=None):
    bpy.ops.object.select_all(action='DESELECT')
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    if mesh:
        mesh.select_set(True)


def fit_joints(rig, landmarks):
    select(rig)
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        bones = rig.data.edit_bones
        for side, sign in (('', 1), ('Left', 1), ('Right', -1)):
            chains = (CENTER,) if not side else (ARM, LEG)
            for chain in chains:
                for name in chain:
                    bone = bones['mixamorig:'+side+name]
                    if name == 'Hand':
                        continue
                    bone.use_connect = False
                    x,y,z = landmarks[name]
                    bone.head = Vector((sign*x,y,z))
                for name, child in zip(chain, chain[1:]):
                    parent = bones['mixamorig:'+side+name]
                    successor = bones['mixamorig:'+side+child]
                    parent.tail = successor.head
                    successor.use_connect = True
                if chain == ARM:
                    continue
                end = bones['mixamorig:'+side+chain[-1]]
                direction = end.head - end.parent.head
                end.tail = end.head + direction.normalized()*.015
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')


def weights_at(mesh, index):
    return {mesh.vertex_groups[a.group].name:a.weight for a in mesh.data.vertices[index].groups
            if a.weight > 0}


def body_weights(rig, body):
    # Heat weighting happens on a temporary copy. Preserve the fitted hand weights
    # and blend back into the recalculated weights along each forearm.
    temp = bpy.data.objects.new('Body weight calculation', body.data.copy())
    bpy.context.scene.collection.objects.link(temp)
    temp.matrix_world = body.matrix_world.copy()
    modifier = next(m for m in body.modifiers if m.type == 'ARMATURE' and m.object == rig)
    try:
        select(rig, temp)
        bpy.ops.object.parent_set(type='ARMATURE_AUTO')
        updates = []
        to_rig = rig.matrix_world.inverted() @ body.matrix_world
        for vertex in body.data.vertices:
            old = weights_at(body, vertex.index)
            auto = weights_at(temp, vertex.index)
            if not auto:
                raise ValueError(f'Automatic weighting left {body.name} vertex {vertex.index} unbound')
            side = 'Left' if (to_rig @ vertex.co).x > 0 else 'Right'
            prefix = 'mixamorig:'+side
            z = (to_rig @ vertex.co).z
            wrist = rig.data.bones[prefix+'Hand'].head_local.z
            arm = sum(w for name,w in old.items() if name.startswith(prefix+'Hand')
                      or name == prefix+'ForeArm')
            keep = min(1,max(0,1-(z-wrist-.035)/.095))*arm
            if any(name.startswith(prefix+'Hand') for name in old) and z <= wrist+.035:
                keep = 1
            weights = {name:auto.get(name,0)*(1-keep)+old.get(name,0)*keep
                       for name in auto.keys() | old.keys()}
            weights = {name:w for name,w in weights.items() if w > .0001}
            total = sum(weights.values())
            updates.append({name:w/total for name,w in weights.items()})
        body.vertex_groups.clear()
        groups = {b.name:body.vertex_groups.new(name=b.name)
                  for b in rig.data.bones if b.use_deform}
        for index, weights in enumerate(updates):
            for name, weight in weights.items():
                groups[name].add([index],weight,'REPLACE')
        modifier.use_deform_preserve_volume = True
    finally:
        data = temp.data
        bpy.data.objects.remove(temp, do_unlink=True)
        bpy.data.meshes.remove(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save', action='store_true')
    if '--' in sys.argv:
        arguments = sys.argv[sys.argv.index('--')+1:]
    else:
        arguments = sys.argv[1:] if sys.argv[0].endswith('.py') else []
    args = parser.parse_args(arguments)
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    objects = bpy.context.scene.objects
    rigs = []
    for label, landmarks in [('female',FEMALE),('male',MALE)]:
        rig = objects.get(f'cel-shaded-{label}-rig')
        if rig is None:
            continue
        body = next(o for o in rig.children if o.type == 'MESH' and o.data.get('fitted_hands_v1'))
        if any(not b.matrix_basis.is_identity for b in rig.pose.bones):
            raise ValueError('Clear the character pose to fit the rest skeleton')
        fit_joints(rig, landmarks)
        bpy.context.view_layer.update()
        body_weights(rig, body)
        rigs.append(rig)
        print(f'{rig.name} body joints fitted and weights rebuilt', flush=True)
    if not rigs:
        raise ValueError('Open a cel-shaded character or the comparison scene')
    bpy.ops.object.select_all(action='DESELECT')
    for rig in rigs:
        rig.select_set(True)
        rig.data.display_type = 'STICK'
    bpy.context.view_layer.objects.active = rigs[0]
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='DESELECT')
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath, check_existing=False)


if __name__ == '__main__':
    main()
