"""Run in background Blender with the editable HDD character open."""
import json
from pathlib import Path
import runpy
import tempfile

import bpy
import numpy as np

root = Path(__file__).resolve().parents[1]
shape = runpy.run_path(str(root/'scripts/shape_body.py'))
profile = root/'assets/characters/hunyuan_female/character.json'
assert bpy.app.background
assert Path(bpy.data.filepath).resolve() == Path(json.loads(profile.read_text())['model_file'])
body = bpy.context.scene.objects['female_body']
objects = [body, *body.children]


def snapshot():
    graph = bpy.context.evaluated_depsgraph_get()
    return [shape['coordinates'](obj.evaluated_get(graph)) for obj in objects]


original = [shape['coordinates'](obj) for obj in objects]
shape['install'](body, profile)
keys = body.data.shape_keys.key_blocks
assert len(keys) == 50, len(keys)
trousers = next(o for o in body.children if o.get('garment_type') == 'trousers')
trouser_keys = trousers.data.shape_keys.key_blocks
for key in trouser_keys:
    if key.name.startswith('Fit - '):
        key.value = 0
for key in list(keys)[1:]:
    key.value = 0
for key in list(keys)[1:]:
    key.value = .1
    result = snapshot()
    assert np.isfinite(result[0]).all() and not np.allclose(result[0], original[0]), key.name
    for obj, points, start in zip(objects[1:], result[1:], original[1:]):
        if key.name in obj.data.shape_keys.key_blocks:
            assert not np.allclose(points, start), (obj.name,key.name)
    key.value = 0
for a,b in zip(snapshot(),original):
    assert np.allclose(a,b,atol=2e-6),np.max(np.abs(a-b))
keys['Shape - Waist width'].value = -.1
shape['install'](body, profile)
assert len(keys) == 50
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)/'character.json'
    path.write_bytes(profile.read_bytes())
    shape['save_settings'](body,path)
    assert json.loads(path.read_text())['body_shape']['values']['Waist width'] == -.1
print('PASS', [(o.name,len(o.data.shape_keys.key_blocks)) for o in objects])

# Check each side, connected rest joints, repeat fitting and a real pose.
import sys
sys.path.insert(0, str(root))
keys['Shape - Waist width'].value = 0

# Changing body proportions and garment clearance must work independently.
trouser_index = objects.index(trousers)
reference = snapshot()
for side, direction in (('L', 1), ('R', -1)):
    control = keys['Shape - Thigh length '+side]
    control.value = .1
    baseline = reference[trouser_index]
    delta = snapshot()[trouser_index] - baseline
    # Check a full leg, since a faulty mask can still shift a few center vertices.
    assert np.count_nonzero((baseline[:,0]*direction > .04) & (abs(delta[:,2]) > .01)) > 1000
    assert abs(delta[baseline[:,0]*direction < -.04]).max() < 1e-5
    control.value = 0
for suffix in ('', ' L', ' R'):
    for label in ('Knee width', 'Calf thickness'):
        key = keys['Shape - '+label+suffix]
        key.value = -.18
        changed = snapshot()
        assert np.allclose(reference[trouser_index],changed[trouser_index],atol=2e-6)
        if suffix:
            opposite = reference[0][:,0] * (1 if suffix == ' L' else -1) < -.04
            assert np.allclose(reference[0][opposite],changed[0][opposite],atol=2e-6)
        key.value = 0
    for label in ('Knee room', 'Calf width'):
        key = trouser_keys['Fit - '+label+suffix]
        key.value = .15
        changed = snapshot()
        assert abs(reference[trouser_index]-changed[trouser_index]).max() > .001
        assert np.allclose(reference[0],changed[0],atol=2e-6)
        key.value = 0

# Exercise the evaluated Edit Mode mesh, including the active key at a negative value.
keys['Shape - Hips width'].value = -.16
keys['Shape - Knee width'].value = .2
trouser_keys['Fit - Knee room'].value = .1
for obj, name in [(body, 'Shape - Hips width'), (body, 'Basis'),
                  (trousers, 'Fit - Knee room')]:
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    obj.active_shape_key_index = obj.data.shape_keys.key_blocks.find(name)
    before_edit = snapshot()[objects.index(obj)]
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        points = np.empty(before_edit.size, dtype=np.float32)
        mesh.vertices.foreach_get('co', points)
        evaluated.to_mesh_clear()
        assert np.allclose(before_edit,points.reshape(-1,3),atol=2e-6),name
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    assert np.allclose(before_edit,snapshot()[objects.index(obj)],atol=2e-6)
keys['Shape - Hips width'].value = 0
keys['Shape - Knee width'].value = 0
trouser_keys['Fit - Knee room'].value = 0
print('PASS independent trouser controls and Edit Mode preview')
shape['fit_bones'](body, profile, create=True)
rig = body.find_armature()
assert len(rig.data.bones) == 77
assert all(not b.parent or b.use_connect for b in rig.data.bones)
for obj in objects:
    groups = {g.index for g in obj.vertex_groups if g.name.startswith('mixamorig:')}
    assert all(any(w.group in groups and w.weight > 0 for w in v.groups) for v in obj.data.vertices)


def rest():
    return {bone.name: np.array(bone.tail_local) for bone in rig.data.bones}


neutral = rest()
start = snapshot()
keys['Shape - Arm length L'].value = .1
delta = snapshot()[0]-start[0]
assert abs(delta[original[0][:,0] < -.05]).max() < 1e-5
assert abs(delta[:,2]).max() > .01
shape['fit_bones'](body,profile)
extended = rest()
assert extended['mixamorig:LeftForeArm'][2] < neutral['mixamorig:LeftForeArm'][2]-.01
assert np.allclose(extended['mixamorig:RightForeArm'], neutral['mixamorig:RightForeArm'])
shape['fit_bones'](body,profile)
assert all(np.allclose(v,extended[k],atol=1e-6) for k,v in rest().items())
keys['Shape - Arm length L'].value = 0
shape['fit_bones'](body,profile)
assert all(np.allclose(v,neutral[k],atol=1e-6) for k,v in rest().items())
hand = rig.pose.bones['mixamorig:LeftHand']
hand.rotation_mode = 'XYZ'
hand.rotation_euler.x = .4
posed = snapshot()
assert abs(posed[0]-start[0]).max() > .005
for a,b in zip(posed[1:],start[1:]):
    assert np.allclose(a,b,atol=1e-5)
hand.rotation_euler.x = 0
for side in ('Left','Right'):
    for digit in ('Thumb','Index','Middle','Ring','Pinky'):
        bone = rig.pose.bones['mixamorig:'+side+'Hand'+digit+'1']
        bone.rotation_mode = 'XYZ'
        bone.rotation_euler.x = .35
        assert abs(snapshot()[0]-start[0]).max() > .0001, bone.name
        bone.rotation_euler.x = 0
print('PASS independent arms, connected bones, repeat fitting, hand and finger poses')

# A custom template needs no human landmarks.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)/'character.json'
    path.write_text(json.dumps({'body_shape': {'template':'custom','regions': {
        'Tail': {'center':[.9,.5,.5], 'radius':[.45,1,1], 'pivot':[.55,.5,.5],
                 'scale':[1,0,0]}},'values':{'Tail':.2}}}))
    bpy.ops.mesh.primitive_uv_sphere_add()
    other = bpy.context.object
    shape['install'](other,path)
    assert len(other.data.shape_keys.key_blocks) == 2
    assert shape['coordinates'](other.evaluated_get(bpy.context.evaluated_depsgraph_get()))[:,0].max() > 1.1
print('PASS custom anatomy')
