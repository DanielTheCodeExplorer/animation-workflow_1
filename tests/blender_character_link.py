"""Run with background Blender. Only temporary files are changed."""
import json
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from scripts.load_character import load_character
from scripts.shape_body import fit_bones

record = json.loads((root/'assets/characters/hunyuan_female/character.json').read_text())
bpy.ops.wm.open_mainfile(filepath=record['model_file'])
with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    profile = folder/'character.json'
    model = folder/'master.blend'
    updated = folder/'updated.blend'
    scene = folder/'scene.blend'
    record['model_file'] = str(model)
    profile.write_text(json.dumps(record))
    body = bpy.context.scene.objects[record['asset']['body']]
    key = 'Shape - Waist width'
    bpy.ops.wm.save_as_mainfile(filepath=str(model), copy=True)
    body.data.shape_keys.key_blocks[key].value = .12
    fit_bones(body, profile)
    bpy.ops.wm.save_as_mainfile(filepath=str(updated), copy=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = load_character(profile)
    rig.location.x = 2.4
    arm = rig.pose.bones['mixamorig:LeftArm']
    arm.rotation_mode = 'XYZ'
    arm.rotation_euler.x = .3
    arm.keyframe_insert(data_path='rotation_euler',frame=1)
    rig.pose.bones['mixamorig:RightArm'].rotation_quaternion.y = .1
    action = rig.animation_data.action.name
    updated.replace(model)
    load_character(profile)

    def check():
        objects = bpy.context.scene.objects
        assert len(objects) == 5
        rig = objects[record['asset']['rig']]
        assert rig.animation_data.action.name == action
        assert abs(rig.location.x-2.4) < 1e-5
        assert abs(rig.pose.bones['mixamorig:LeftArm'].rotation_euler.x-.3) < 1e-5
        assert abs(rig.pose.bones['mixamorig:RightArm'].rotation_quaternion.y-.1) < 1e-5
        for part in ('body', 'trousers', 'wrap_top'):
            obj = objects[record['components'][part]]
            assert obj.find_armature() == rig
            assert abs(obj.data.shape_keys.key_blocks[key].value-.12) < 1e-5, part

    check()
    bpy.ops.wm.save_as_mainfile(filepath=str(scene))
    bpy.ops.wm.open_mainfile(filepath=str(scene))
    check()
    print('PASS body and clothing refresh, animation, pose and placement')
