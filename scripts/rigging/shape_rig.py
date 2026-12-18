"""Bind a standing assembly once, then refit its rest joints from the original fit."""
import json

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from scripts.rigging import fit_character as fit
from scripts.rigging.helpers.fit_profile import apply_fit, capture, select


def transfer(source, target, rig, kind):
    """Interpolate weights on the target without changing its topology or keys."""
    if kind == 'hair':
        group = target.vertex_groups.new(name='mixamorig:Head')
        group.add(list(range(len(target.data.vertices))), 1, 'REPLACE')
    else:
        select(source, target)
        result = bpy.ops.object.data_transfer(
            data_type='VGROUP_WEIGHTS', vert_mapping='POLYINTERP_NEAREST',
            layers_select_src='ALL', layers_select_dst='NAME', use_create=True)
        if 'FINISHED' not in result:
            raise ValueError(f'Weight transfer failed on {target.name}')
    occupied = {g.index for g in target.vertex_groups if g.name.startswith('mixamorig:')}
    if any(not any(w.group in occupied and w.weight > 0 for w in v.groups)
           for v in target.data.vertices):
        raise ValueError(f'Missing skin weights on {target.name}')
    modifier = target.modifiers.new('Body rig', 'ARMATURE')
    modifier.object = rig
    modifier.use_deform_preserve_volume = True


def exclude_arms(source):
    """Prevent nearby hands from influencing trousers or a sleeveless top."""
    arms = [g for g in source.vertex_groups if 'Arm' in g.name or 'Hand' in g.name]
    indices = {g.index for g in arms}
    remove = [v.index for v in source.data.vertices
              if sum(w.weight for w in v.groups if w.group in indices) > .5]
    bm = bmesh.new()
    try:
        bm.from_mesh(source.data)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.verts[i] for i in remove], context='VERTS')
        bm.to_mesh(source.data)
    finally:
        bm.free()
    for group in reversed(arms):
        source.vertex_groups.remove(group)
    select(source)
    bpy.ops.object.vertex_group_normalize_all(lock_active=False)
    bpy.context.view_layer.update()


def build(body, parts):
    """Run the finger splitter on a disposable copy. Preserve the original sculpt."""
    targets = [(body, 'body'), *parts]
    if bpy.context.mode != 'OBJECT' or any(obj.find_armature() or
            any(g.name.startswith('mixamorig:') for g in obj.vertex_groups)
            for obj, _ in targets):
        raise ValueError('Use an unbound assembly in Object Mode')
    source = body.copy()
    source.data = body.data.copy()
    mesh = source.data
    collection = body.users_collection[0]
    collection.objects.link(source)
    rig = bpy.data.objects.new(body.name+' rig', bpy.data.armatures.new(body.name+' bones'))
    collection.objects.link(rig)
    try:
        source.shape_key_clear()
        source.vertex_groups.clear()
        source.modifiers.clear()
        source.parent = None
        source.matrix_world = Matrix.Identity(4)
        center, size = fit.standing.bounds(v.co for v in mesh.vertices)
        shift = Matrix.Translation(Vector((0,0,size.z/2))-center)
        mesh.transform(shift)
        chains, regions = fit.standing.locate(source)
        fit.edit_chains(rig, chains, 'mixamorig:')
        fixed = fit.fit_digits(source, rig, regions)
        fit.connect(rig)
        fit.bind_body(source, rig, fixed)
        rig.matrix_world = body.matrix_world @ shift.inverted()
        rig.data.display_type = 'STICK'
        bpy.context.view_layer.update()
        sleeveless = [(obj,kind) for obj,kind in parts
                      if obj.get('garment_type') in ('top','trousers')]
        for obj, kind in targets:
            if (obj,kind) not in sleeveless:
                transfer(source, obj, rig, kind)
        if sleeveless:
            exclude_arms(source)
            for obj, kind in sleeveless:
                transfer(source, obj, rig, kind)
        if body.parent is None:
            body.parent = rig
            body.matrix_parent_inverse = rig.matrix_world.inverted()
        rig['shape_body'] = body
        return rig
    except Exception:
        for obj, _ in targets:
            for mod in list(obj.modifiers):
                if mod.type == 'ARMATURE' and mod.object == rig:
                    obj.modifiers.remove(mod)
            for group in list(obj.vertex_groups):
                if group.name.startswith('mixamorig:'):
                    obj.vertex_groups.remove(group)
        bpy.data.armatures.remove(rig.data, do_unlink=True)
        raise
    finally:
        bpy.data.objects.remove(source, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        select(body)


def refit(body, displacement):
    """Recompute from a persistent neutral skeleton. Never sum successive fits."""
    rig = body.find_armature()
    if not rig or bpy.context.mode != 'OBJECT':
        raise ValueError('Select a bound body in Object Mode')
    if rig.get('shape_body',body) != body:
        raise ValueError('Use the main body mesh to adjust this skeleton')
    previous = json.dumps(capture(rig))
    if rig.get('shape_last', previous) != previous:
        raise ValueError('Rest bones were edited manually. Refit cancelled to preserve those edits.')
    baseline = rig.get('shape_neutral', previous)
    profile = json.loads(baseline)
    joints = [(name, bone, key) for name,bone in profile['bones'].items()
              for key in ('head','tail') if key in bone]
    transform = body.matrix_world.inverted() @ rig.matrix_world
    points = np.array([transform @ Vector(bone[key]) for _,bone,key in joints])
    offsets = displacement(points, [name for name,_,_ in joints])
    inverse = transform.to_3x3().inverted()
    for (_,bone,key), offset in zip(joints, offsets):
        bone[key] = list(Vector(bone[key]) + inverse @ Vector(offset))
    active = bpy.context.view_layer.objects.active
    selected = bpy.context.selected_objects
    try:
        apply_fit(rig,profile)
        rig['shape_body'] = body
        rig['shape_neutral'] = baseline
        rig['shape_last'] = json.dumps(capture(rig))
    finally:
        rig.select_set(False)
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
