"""Round-trip checks; skipped by normal Python and run inside Blender."""

import contextlib
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

try:
    import bpy
except ImportError:
    bpy = None

import run_blender as runner


@unittest.skipUnless(bpy is not None, 'requires Blender Python')
class BlenderSyncTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        source = Path(runner.__file__).parent / 'code'
        for name in ('create_human.py', 'bone.py', 'human_settings.py'):
            shutil.copy(source / name, self.root / name)
        self.script = self.root / 'create_human.py'
        self.settings = self.root / 'human_settings.py'
        runner.run_script(self.script)

    def tearDown(self):
        runner.stop_scene_sync()
        self.temporary.cleanup()

    def state(self):
        return bpy.app.driver_namespace[runner.SYNC_STATE_KEY]

    def test_object_pose_edit_bones_and_roll_survive_rebuild(self):
        obj = bpy.data.objects['Human']
        obj.location = (1, 2, 3)
        obj.scale = (1.2, 1.1, 0.9)
        obj.rotation_euler.z = .2
        bone = obj.pose.bones['Forearm.L']
        bone.rotation_mode = 'XYZ'
        bone.rotation_euler.y = .4
        runner.poll_scene_sync(self.state(), force=True)
        runner.run_script(self.script)
        obj = bpy.data.objects['Human']
        self.assertEqual(tuple(obj.location), (1, 2, 3))
        self.assertAlmostEqual(obj.scale.x, 1.2, places=6)
        self.assertAlmostEqual(obj.rotation_euler.z, .2, places=6)
        self.assertAlmostEqual(obj.pose.bones['Forearm.L'].rotation_euler.y, .4, places=6)
        bpy.ops.object.mode_set(mode='EDIT')
        obj.data.edit_bones['Head'].tail.z += .18
        obj.data.edit_bones['Head'].roll = .27
        runner.poll_scene_sync(self.state(), force=True)
        bpy.ops.object.mode_set(mode='OBJECT')
        runner.run_script(self.script)
        obj = bpy.data.objects['Human']
        saved, _ = runner.read_settings(self.settings, 'HUMAN')
        self.assertAlmostEqual(obj.data.bones['Head'].tail_local.z, 1.98, places=5)
        self.assertAlmostEqual(runner.capture_bound_object(obj, saved)['bones']['Head']['roll'], .27, places=6)
        self.assertEqual(len(bpy.data.armatures), 1)
        self.assertNotIn('Cube', bpy.context.scene.objects)

    def test_timer_debounce_and_modal_edit_protection(self):
        before = self.settings.read_bytes()
        bpy.data.objects['Human'].location.x = 5
        with patch.object(runner, 'scene_is_busy', return_value=True):
            runner.poll_scene_sync(self.state(), force=True)
        self.assertEqual(self.settings.read_bytes(), before)
        with patch.object(runner.time, 'monotonic', side_effect=[1., 1.2, 1.8]):
            runner.poll_scene_sync(self.state())
            runner.poll_scene_sync(self.state())
            self.assertEqual(self.settings.read_bytes(), before)
            runner.poll_scene_sync(self.state())
        saved, _ = runner.read_settings(self.settings, 'HUMAN')
        self.assertEqual(saved['object']['location'][0], 5)

    def test_rename_keeps_binding_and_editor_change_wins(self):
        obj = bpy.data.objects['Human']
        obj.name = 'Renamed human'
        obj.location.x = 6
        runner.poll_scene_sync(self.state(), force=True)
        saved, _ = runner.read_settings(self.settings, 'HUMAN')
        self.assertEqual(saved['object']['location'][0], 6)
        external = self.settings.read_text() + '# editor owns this change\n'
        self.settings.write_text(external)
        obj.location.x = 9
        with contextlib.redirect_stdout(io.StringIO()):
            runner.poll_scene_sync(self.state(), force=True)
        self.assertEqual(self.settings.read_text(), external)

    def test_no_sync_disables_timer_without_writing_pending_edits(self):
        original = self.settings.read_bytes()
        bpy.data.objects['Human'].location.x = 9
        runner.run_script(self.script, sync=False)
        self.assertNotIn(runner.SYNC_STATE_KEY, bpy.app.driver_namespace)
        self.assertEqual(self.settings.read_bytes(), original)
        self.assertEqual(bpy.data.objects['Human'].location.x, 0)


if __name__ == '__main__':
    unittest.main()
