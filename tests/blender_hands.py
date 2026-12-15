"""Run inside background Blender on a fitted character or comparison file."""

from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Quaternion
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from characters.repair.repair_rig import body_mesh, repair_rig


def positions(obj):
    bpy.context.view_layer.update()
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    coords = np.empty(3*len(mesh.vertices), dtype=np.float32)
    mesh.vertices.foreach_get('co', coords)
    return coords.reshape(-1, 3)


def check_rotation(rig, obj, name, rest, moving, stationary):
    bone = rig.pose.bones[name]
    original = bone.matrix_basis.copy()
    mode = bone.rotation_mode
    try:
        bone.rotation_mode = 'QUATERNION'
        bone.rotation_quaternion = Quaternion((1, 0, 0), .5)
        distance = np.linalg.norm(positions(obj) - rest, axis=1)
        assert np.isfinite(distance).all(), name
        assert distance[moving].max() > bone.length*.02, name
        assert distance[stationary].max() < bone.length*.001, name
    finally:
        bone.rotation_mode = mode
        bone.matrix_basis = original


def check_hands(rig):
    obj = body_mesh(rig)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    assert all(e.is_contiguous for e in bm.edges), 'Open or flipped seam'
    bm.free()
    rest = positions(obj)
    names = [g.name for g in obj.vertex_groups]
    hands = {}
    for side in ('Left', 'Right'):
        prefix = 'mixamorig:'+side+'Hand'
        digits = {d:[] for d in ('Thumb','Index','Middle','Ring','Pinky')}
        for v in obj.data.vertices:
            for assignment in v.groups:
                name = names[assignment.group]
                if name.startswith(prefix) and name != prefix and assignment.weight > .55:
                    digits[name[len(prefix):-1]].append(v.index)
        for digit, vertices in digits.items():
            assert vertices, (side, digit)
            others = [i for d,ids in digits.items() if d != digit for i in ids]
            for joint in range(1, 5):
                check_rotation(rig, obj, prefix+digit+str(joint), rest, vertices, others)
        hands[side] = [i for ids in digits.values() for i in ids]
    for side, opposite in [('Left','Right'), ('Right','Left')]:
        for part in ('Hand', 'ForeArm', 'Arm'):
            check_rotation(rig, obj, 'mixamorig:'+side+part, rest, hands[side], hands[opposite])
    print(rig.name, 'passed 40 finger and 6 arm rotations', flush=True)


def check_variations(original):
    source = body_mesh(original)
    for label, scale in [('small', (.65,.65,.65)), ('wide', (1.31,1.19,.94)),
                         ('tall', (.9,.93,1.25)), ('angled', (1,1,1))]:
        transform = Matrix.Diagonal((*scale, 1))
        if label == 'angled':
            transform = Matrix.Rotation(.62, 4, 'Y')
        rig = original.copy()
        rig.data = original.data.copy()
        rig.name = label+'-test'
        obj = source.copy()
        obj.data = source.data.copy()
        obj.parent = rig
        for modifier in obj.modifiers:
            if modifier.type == 'ARMATURE':
                modifier.object = rig
        for item in (rig, obj):
            bpy.context.scene.collection.objects.link(item)
            item.data.transform(transform)
        bpy.context.view_layer.update()
        fitted = obj.data.get('fitted_hands_v1')
        before = len(obj.data.vertices)
        repair_rig(rig, split_fingers=not fitted, refit=True)
        after = len(obj.data.vertices)
        if fitted:
            assert before == after
        repair_rig(rig)
        assert len(obj.data.vertices) == after
        check_hands(rig)


if __name__ == '__main__':
    assert bpy.app.background, 'Use background Blender. Tests make temporary poses and copies.'
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    rigs = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
    assert rigs
    for rig in rigs:
        check_hands(rig)
        if '--variants' in sys.argv:
            check_variations(rig)
