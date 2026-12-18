"""Run with background Blender. Exercise rest fits without saving any models."""

import json
from pathlib import Path
import sys
import tempfile

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.rigging.capture_fit import save_fit
from scripts.rigging.helpers.fit_profile import apply_fit, capture, find_rig, select


def check_fit(path):
    data = json.loads(path.read_text())
    model = path.parent/data['model_file']
    bpy.ops.wm.open_mainfile(filepath=str(model))
    if not bpy.context.scene.objects:
        # The bots are collection libraries, so append them to an empty scene.
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(model)) as (_, target):
            target.collections = [data['asset']['collection']]
        bpy.context.scene.collection.children.link(target.collections[0])
        bpy.context.view_layer.update()
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    rig = find_rig(data)
    original = {b.name:b.matrix_local.copy() for b in rig.data.bones}
    apply_fit(rig, data['skeleton'])
    for bone in rig.data.bones:
        assert all((a-b).length < 1e-4 for a,b in zip(original[bone.name], bone.matrix_local)), bone.name

    # Save an unsaved Edit Mode change, reset the rig and read the correction back.
    name = 'mixamorig:LeftArm'
    select(rig)
    bpy.ops.object.mode_set(mode='EDIT')
    elbow = rig.data.edit_bones[name]
    elbow.tail.z += .012
    target = elbow.tail.copy()
    with tempfile.TemporaryDirectory() as folder:
        test = Path(folder)/'asset.json'
        test.write_text('{"description":"keep me"}')
        save_fit(test, json.loads(test.read_text()), rig)
        saved = json.loads(test.read_text())
        assert saved['description'] == 'keep me'
    bpy.ops.object.mode_set(mode='OBJECT')
    apply_fit(rig, data['skeleton'])
    assert (rig.data.bones[name].tail_local-target).length > .01
    apply_fit(rig, saved['skeleton'])
    assert (rig.data.bones[name].tail_local-target).length < 1e-5
    for bone in rig.data.bones:
        if bone.use_connect:
            assert (bone.parent.tail_local-bone.head_local).length < 1e-5

    invalid = capture(rig)
    invalid['bones'][name]['tail'][0] = float('nan')
    try:
        apply_fit(rig, invalid)
    except ValueError:
        assert (rig.data.bones[name].tail_local-target).length < 1e-5
    else:
        raise AssertionError('Invalid fit accepted')
    print('Passed', path.name, flush=True)


if __name__ == '__main__':
    assert bpy.app.background
    paths = sorted((ROOT/'assets').glob('characters/*/character.json'))
    assert paths
    for path in paths:
        if json.loads(path.read_text())['model_file'].endswith('.blend'):
            check_fit(path)
