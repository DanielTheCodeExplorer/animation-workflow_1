"""Bake synchronized Mixamo idle and walk clips onto the comparison rigs."""

from pathlib import Path
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Quaternion, Vector

HERE = Path(__file__).resolve().parent
CLIPS = HERE.parents[1] / 'characters' / 'xbot' / 'actions'
sys.path.insert(0, str(HERE.parents[1]))
try:
    from characters.repair.finger_fit import components
finally:
    sys.path.pop(0)
PREFIX = 'mixamorig:'
IDLE = 60
CYCLES = 4
BLEND = 10
LIMBS = ('Arm', 'ForeArm', 'Hand', 'UpLeg', 'Leg')
SIDES = ('Left', 'Right')
BONES = ['Hips','Spine','Spine1','Spine2','Neck','Head']
BONES += [side+part for side in SIDES
          for part in ('Shoulder', *LIMBS,'Foot','ToeBase')]


def read_clip(name, limit=None):
    """Sample the source in Blender world coordinates, including the FBX axes."""
    scene = bpy.context.scene
    blocks = [bpy.data.objects, bpy.data.actions, bpy.data.armatures,
              bpy.data.meshes, bpy.data.materials, bpy.data.images]
    original = [set(block) for block in blocks]
    try:
        bpy.ops.import_scene.fbx(filepath=str(CLIPS / (name+'.fbx')), use_anim=True,
                                 use_custom_props=False)
        rig, = [o for o in set(bpy.data.objects)-original[0] if o.type == 'ARMATURE']
        start, end = map(round, rig.animation_data.action.frame_range)
        rest = {n:(rig.matrix_world @ rig.data.bones[PREFIX+n].matrix_local).to_quaternion()
                for n in BONES}
        hips = rig.matrix_world @ rig.data.bones[PREFIX+'Hips'].head_local
        samples = []
        for frame in range(start, min(end+1, start+limit) if limit else end+1):
            scene.frame_set(frame)
            rotations, directions = {}, {}
            for n in BONES:
                bone = rig.pose.bones[PREFIX+n]
                world = rig.matrix_world @ bone.matrix
                rotations[n] = world.to_quaternion() @ rest[n].inverted()
                directions[n] = world.col[1].xyz.normalized()
            shift = (rig.matrix_world @ rig.pose.bones[PREFIX+'Hips'].head - hips) / hips.z
            samples.append((rotations, directions, shift))
        return samples
    finally:
        for obj in set(bpy.data.objects)-original[0]:
            bpy.data.objects.remove(obj, do_unlink=True)
        for data, prior in zip(blocks[1:], original[1:]):
            for item in set(data)-prior:
                if item.users == 0:
                    data.remove(item)


def retarget(rig, sample):
    """Transfer global rotations and limb directions across different rest poses."""
    motion, directions, shift = sample
    delta = motion.copy()
    bones = rig.data.bones
    for side in SIDES:
        sign = 1 if side == 'Left' else -1
        for part in LIMBS:
            name = side+part
            limb = bones[PREFIX+name]
            rest = (limb.tail_local-limb.head_local).normalized()
            direction = directions[name].copy()
            if part in ('Arm','ForeArm'):
                # Keep the swinging arms clear of the wider characters' hips.
                direction.x = sign*max(.24 if part == 'Arm' else .045, sign*direction.x)
            if part in ('UpLeg','Leg'):
                direction.x += rest.x*.42
            delta[name] = rest.rotation_difference(direction.normalized())
    local = {}
    for name in BONES:
        bone = bones[PREFIX+name]
        parent = bone.parent
        while parent and not parent.use_deform:
            parent = parent.parent
        inherited = delta[parent.name.removeprefix(PREFIX)] if parent else Quaternion()
        basis = bone.matrix_local.to_quaternion()
        local[name] = basis.inverted() @ inherited.inverted() @ delta[name] @ basis
    return local, shift * bones[PREFIX+'Hips'].head_local.z


def sequence(rig, idle, walk):
    still = [retarget(rig, s) for s in idle]
    stride = [retarget(rig, s) for s in walk[:-1]]  # Last FBX frame repeats the first.
    result = still[:IDLE]
    for i in range(CYCLES*len(stride)):
        pose, shift = stride[i % len(stride)]
        if i < BLEND or i >= CYCLES*len(stride)-BLEND:
            entering = i < BLEND
            phase = i if entering else CYCLES*len(stride)-1-i
            t = (phase+1)/(BLEND+1)
            weight = t*t*(3-2*t)
            other, offset = still[IDLE+i] if entering else still[0]
            pose = {n:other[n].slerp(pose[n],weight) for n in BONES}
            shift = offset.lerp(shift,weight)
        result.append((pose,shift))
    return result


def curve(action, rig, path, values):
    for index, component in enumerate(zip(*values)):
        fc = action.fcurve_ensure_for_datablock(rig, path, index=index)
        fc.keyframe_points.add(len(component))
        fc.keyframe_points.foreach_set('co', np.column_stack(
            (np.arange(1,len(component)+1), component)).astype('f').ravel())
        for point in fc.keyframe_points:
            point.interpolation = 'LINEAR'
        fc.update()


def bake(rig, frames):
    animation = rig.animation_data_create()
    action = bpy.data.actions.new(rig.name+' | Idle to walk')
    action['comparison_test'] = True
    animation.action = action
    for name in BONES:
        bone = rig.pose.bones[PREFIX+name]
        bone.rotation_mode = 'QUATERNION'
        rotations = [pose[name] for pose, _ in frames]
        for a,b in zip(rotations, rotations[1:]):
            if a.dot(b) < 0:
                b.negate()
        curve(action, rig, bone.path_from_id('rotation_quaternion'), rotations)
    hips = rig.pose.bones[PREFIX+'Hips']
    inverse = hips.bone.matrix_local.to_quaternion().inverted()
    curve(action, rig, hips.path_from_id('location'), [inverse @ shift for _,shift in frames])


def ground(scene, rigs):
    """Correct the root height using the lowest evaluated sole at each frame."""
    bodies = [next(o for o in r.children if o.type=='MESH') for r in rigs]
    buffers = [np.empty(3*len(o.data.vertices),dtype='f') for o in bodies]
    heights = [[] for _ in rigs]
    floor = scene.objects['Studio floor'].location.z
    for frame in range(1, scene.frame_end+1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        for obj, buf, offsets in zip(bodies,buffers,heights):
            mesh = obj.evaluated_get(graph).data
            mesh.vertices.foreach_get('co',buf)
            offsets.append(floor - (buf[2::3].min()+obj.matrix_world.translation.z))
    for rig, offsets in zip(rigs, heights):
        hips = rig.pose.bones[PREFIX+'Hips']
        up = hips.bone.matrix_local.to_quaternion().inverted() @ Vector((0,0,1))
        action = rig.animation_data.action
        for index in range(3):
            fc = action.fcurve_ensure_for_datablock(rig, hips.path_from_id('location'), index=index)
            for key, correction in zip(fc.keyframe_points, offsets):
                key.co.y += up[index]*correction
            fc.update()
        print(rig.name, 'sole adjustments', round(min(offsets),3), round(max(offsets),3), flush=True)


def clean_trousers(rig):
    """Remove stray hand weights on the lower body where hands touch fabric."""
    body = next(obj for obj in rig.children if obj.type == 'MESH')
    arm = {g.index for g in body.vertex_groups if 'Hand' in g.name or 'ForeArm' in g.name}
    mesh = bmesh.new()
    try:
        mesh.from_mesh(body.data)
        layer = mesh.verts.layers.deform.active
        waist = rig.data.bones[PREFIX+'Spine'].head_local.z
        lower = max(components(v for v in mesh.verts if v.co.z < waist), key=len)
        changed = 0
        for vertex in lower:
            weights = vertex[layer]
            stray = arm.intersection(weights.keys())
            if not stray:
                continue
            total = sum(w for idx,w in weights.items() if idx not in stray)
            if total < .5:
                raise ValueError('Check for fused hands before cleaning weights')
            for idx in stray:
                del weights[idx]
            for idx in list(weights.keys()):
                weights[idx] /= total
            changed += 1
        if changed:
            mesh.to_mesh(body.data)
            body.data.update()
            print(rig.name, 'cleared stray weights on', changed, 'vertices')
    finally:
        mesh.free()


def main():
    scene = bpy.context.scene
    rigs = [scene.objects[f'{family}-{label}-rig'] for family in ('hunyuan','cel-shaded')
            for label in ('female','male')]
    for rig in rigs:
        data = rig.animation_data
        if data and (data.nla_tracks or (data.action and not data.action.get('comparison_test'))):
            raise ValueError(f'{rig.name} already has animation')
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    scene.render.fps = 30
    scene.render.fps_base = 1
    idle = read_clip('idle', IDLE+BLEND)
    walk = read_clip('walk')
    for rig in rigs:
        clean_trousers(rig)
        frames = sequence(rig, idle, walk)
        bake(rig, frames)
    scene.frame_start, scene.frame_end = 1,len(frames)
    scene.use_preview_range = False
    scene.sync_mode = 'FRAME_DROP'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.exposure = -1.3
    for name, frame in [('Idle',1),('Walk',IDLE+1),('Return to idle',len(frames)-BLEND+1)]:
        marker = scene.timeline_markers.get(name) or scene.timeline_markers.new(name)
        marker.frame = frame
    bpy.ops.object.select_all(action='DESELECT')
    ground(scene, rigs)
    scene.frame_set(1)
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.overlay.show_overlays = False
    print('FBX test ready', scene.frame_end, flush=True)


if __name__ == '__main__':
    main()
