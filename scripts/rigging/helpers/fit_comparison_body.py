"""Optional heat weights for a standing humanoid. Preserve fitted fingers."""

import bpy
from .fit_profile import select


def weights_at(mesh, index):
    return {mesh.vertex_groups[a.group].name:a.weight for a in mesh.data.vertices[index].groups
            if a.weight > 0}


def body_weights(rig, body):
    # Heat weighting happens on a temporary copy. Preserve the fitted hand weights
    # and blend back into the recalculated weights along each forearm.
    if body.data.users != 1 or body.data.shape_keys:
        raise ValueError('Use one local mesh without shape keys to rebuild weights')
    if any(not b.matrix_basis.is_identity for b in rig.pose.bones):
        raise ValueError('Clear the character pose before rebuilding body weights')
    deform = {b.name for b in rig.data.bones if b.use_deform}
    if any(g.name not in deform for g in body.vertex_groups):
        raise ValueError('Reweighting requires a body with only deform groups')
    height = max(b.tail_local.z for b in rig.data.bones) - min(b.tail_local.z for b in rig.data.bones)
    margin, transition = .035*height/1.9, .095*height/1.9
    modifier = next(m for m in body.modifiers if m.type == 'ARMATURE' and m.object == rig)
    temp = bpy.data.objects.new('Body weight calculation', body.data.copy())
    bpy.context.scene.collection.objects.link(temp)
    temp.matrix_world = body.matrix_world.copy()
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
            keep = min(1,max(0,1-(z-wrist-margin)/transition))*arm
            if any(name.startswith(prefix+'Hand') for name in old) and z <= wrist+margin:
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
