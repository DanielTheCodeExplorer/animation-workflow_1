"""Tests for the new connection; no running Blender or scene changes required."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from blender_connection import connection, run, save


def local_execution(code, port=9876, timeout=30):
    """Execute sent code against a fake bpy module to test its actual behavior."""
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        exec(code, {})
    return output.getvalue()


class ConnectionTests(unittest.TestCase):
    def client(self, chunks):
        client = MagicMock()
        client.__enter__.return_value = client
        client.recv.side_effect = chunks
        return client

    def test_fragmented_unicode_response(self):
        response = json.dumps({'status': 'success', 'result': {'result': 'é\n'}}, ensure_ascii=False).encode()
        split = response.index(b'\xc3') + 1
        client = self.client([response[:split], response[split:]])
        with patch.object(connection.socket, 'create_connection', return_value=client):
            self.assertEqual(connection.execute('print("é")'), 'é\n')
        sent = json.loads(client.sendall.call_args.args[0])
        self.assertEqual(sent['params']['code'], 'print("é")')

    def test_refused_connection_is_an_error(self):
        with patch.object(connection.socket, 'create_connection', side_effect=ConnectionRefusedError):
            with self.assertRaisesRegex(connection.BlenderError, 'No window was launched'):
                connection.execute('pass')

    def test_remote_error_preserves_traceback(self):
        response = {'status': 'error', 'message': json.dumps({'traceback': 'specific failure'})}
        with patch.object(connection.socket, 'create_connection', return_value=self.client([json.dumps(response).encode()])):
            with self.assertRaisesRegex(connection.BlenderError, 'specific failure'):
                connection.execute('bad code')

    def test_disconnect_and_timeout_do_not_retry(self):
        for outcome in (b'', TimeoutError('timed out')):
            with self.subTest(outcome=outcome):
                client = self.client([outcome])
                with patch.object(connection.socket, 'create_connection', return_value=client) as connect:
                    with self.assertRaisesRegex(connection.BlenderError, '[Cc]heck.*[Bb]lender|[Cc]heck the scene'):
                        connection.execute('pass')
                    self.assertEqual(connect.call_count, 1)


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.project = self.folder / 'project.blend'
        self.object = SimpleNamespace(location=[0, 0, 0])
        self.bpy = SimpleNamespace(
            data=SimpleNamespace(filepath=str(self.project), screens=[], objects={'Actor': self.object}),
            ops=SimpleNamespace(wm=SimpleNamespace(save_as_mainfile=MagicMock(return_value={'FINISHED'}))),
        )
        patcher = patch.dict(sys.modules, {'bpy': self.bpy})
        patcher.start()
        self.addCleanup(patcher.stop)

    def script(self, source):
        path = self.folder / 'update.py'
        path.write_text(source)
        return path

    def test_repeated_runs_update_the_same_object(self):
        path = self.script('import bpy\nbpy.data.objects["Actor"].location[0] = 3\n')
        with patch.object(run, 'execute', side_effect=local_execution):
            run.run_file(path, blend=self.project)
            run.run_file(path, blend=self.project)
        self.assertEqual(len(self.bpy.data.objects), 1)
        self.assertIs(self.bpy.data.objects['Actor'], self.object)
        self.assertEqual(self.object.location[0], 3)
        self.bpy.ops.wm.save_as_mainfile.assert_not_called()

    def test_bpy_script_runs_with_arguments(self):
        path = self.folder / 'update.bpy'
        path.write_text('import bpy, sys\nbpy.data.objects["Actor"].location[0] = int(sys.argv[1])\n')
        with patch.object(run, 'execute', side_effect=local_execution):
            run.run_file(path, script_args=['7'])
        self.assertEqual(self.object.location[0], 7)
        self.bpy.ops.wm.save_as_mainfile.assert_not_called()

    def test_wrong_project_blocks_execution_and_saving(self):
        path = self.script('raise AssertionError("must not execute")')
        with patch.object(run, 'execute', side_effect=local_execution), patch.object(save, 'execute', side_effect=local_execution):
            with self.assertRaisesRegex(RuntimeError, 'Wrong Blender project'):
                run.run_file(path, blend=self.folder / 'other.blend')
            with self.assertRaisesRegex(RuntimeError, 'Wrong Blender project'):
                save.save_project(blend=self.folder / 'other.blend')
        self.bpy.ops.wm.save_as_mainfile.assert_not_called()

    def test_execution_restores_environment_on_error(self):
        path = self.script('import sys, os\nprint(sys.argv[1])\nraise RuntimeError("script failed")')
        old_path, old_argv, old_cwd = sys.path[:], sys.argv[:], Path.cwd()
        with patch.object(run, 'execute', side_effect=local_execution):
            with self.assertRaisesRegex(RuntimeError, 'script failed'):
                run.run_file(path, script_args=['hello'])
        self.assertEqual(sys.path, old_path)
        self.assertEqual(sys.argv, old_argv)
        self.assertEqual(Path.cwd(), old_cwd)

    def test_syntax_error_is_caught_before_connection(self):
        with patch.object(run, 'execute') as execute:
            with self.assertRaises(SyntaxError):
                run.run_file(self.script('if broken'))
        execute.assert_not_called()

    def test_script_can_import_a_sibling_package_from_project_root(self):
        package = self.folder / 'example_scene_package'
        package.mkdir()
        (package / '__init__.py').write_text('')
        (package / 'base.py').write_text('def setup_scene():\n    print("scene imported")\n')
        scripts = self.folder / 'animation'
        scripts.mkdir()
        script = scripts / 'example.py'
        script.write_text('from example_scene_package.base import setup_scene\nsetup_scene()\n')
        try:
            with patch.object(run, 'PROJECT_ROOT', self.folder), patch.object(run, 'execute', side_effect=local_execution):
                self.assertIn('scene imported', run.run_file(script))
        finally:
            sys.modules.pop('example_scene_package.base', None)
            sys.modules.pop('example_scene_package', None)

    def test_system_exit_is_handled_without_exiting_the_server(self):
        with patch.object(run, 'execute', side_effect=local_execution):
            run.run_file(self.script('raise SystemExit(0)'))
            with self.assertRaisesRegex(RuntimeError, 'status 2'):
                run.run_file(self.script('raise SystemExit(2)'))

    def test_addon_listing(self):
        self.bpy.app = SimpleNamespace(version_string='test')
        self.bpy.context = SimpleNamespace(
            scene=SimpleNamespace(name='Scene', frame_current=1),
            preferences=SimpleNamespace(addons={'test_addon': object()}),
        )
        with patch.object(connection, 'execute', side_effect=local_execution), patch.object(sys, 'argv', ['connection.py', '--addons']):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                connection.main()
        self.assertIn('test_addon', output.getvalue())
        self.assertIn(str(self.project), output.getvalue())

    def test_save_current_and_save_as(self):
        with patch.object(save, 'execute', side_effect=local_execution):
            save.save_project()
            self.bpy.ops.wm.save_as_mainfile.assert_called_with(filepath=str(self.project), check_existing=False)
            target = self.folder / 'animation' / 'new.blend'
            save.save_project(target)
            self.assertTrue(target.parent.is_dir())
            self.bpy.ops.wm.save_as_mainfile.assert_called_with(filepath=str(target), check_existing=False)

    def test_unsaved_project_requires_destination(self):
        self.bpy.data.filepath = ''
        with patch.object(save, 'execute', side_effect=local_execution):
            with self.assertRaisesRegex(RuntimeError, 'provide a destination'):
                save.save_project()
        self.bpy.ops.wm.save_as_mainfile.assert_not_called()

    def test_save_as_protects_existing_other_project(self):
        target = self.folder / 'other.blend'
        target.touch()
        with patch.object(save, 'execute', side_effect=local_execution):
            with self.assertRaisesRegex(RuntimeError, 'already exists'):
                save.save_project(target)
            self.bpy.ops.wm.save_as_mainfile.assert_not_called()
            save.save_project(target, overwrite=True)
            self.bpy.ops.wm.save_as_mainfile.assert_called_once()

    def test_cancelled_save_is_an_error(self):
        self.bpy.ops.wm.save_as_mainfile.return_value = {'CANCELLED'}
        with patch.object(save, 'execute', side_effect=local_execution):
            with self.assertRaisesRegex(RuntimeError, 'did not finish'):
                save.save_project()


if __name__ == '__main__':
    unittest.main()
