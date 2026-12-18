"""Launcher tests that do not require Blender or a listening MCP server."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import run_blender as runner


class RunnerTests(unittest.TestCase):
    def test_transport_handles_fragmented_response_and_refused_connection(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.recv.side_effect = [b'{"status": "suc', b'cess", "result": {}}']
        with patch.object(runner.socket, 'create_connection', return_value=connection):
            self.assertEqual(runner.request({'type': 'ping'})['status'], 'success')
        with patch.object(runner.socket, 'create_connection', side_effect=ConnectionRefusedError):
            self.assertIsNone(runner.request({'type': 'ping'}))

    def test_remote_error_does_not_look_like_missing_server(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.recv.return_value = json.dumps({'status': 'error', 'message': json.dumps({'traceback': 'bad script'})}).encode()
        with patch.object(runner.socket, 'create_connection', return_value=connection):
            with self.assertRaisesRegex(runner.ScriptError, 'bad script'):
                runner.request({'type': 'execute_code'})

    def test_snapshot_detects_helper_edit_with_same_size_and_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            helper = root / 'bone.py'
            helper.write_text('value = 1')
            before = runner.snapshot(root)
            stat = helper.stat()
            helper.write_text('value = 2')
            runner.os.utime(helper, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            self.assertNotEqual(before, runner.snapshot(root))
            ignored = root / '__pycache__'
            ignored.mkdir()
            (ignored / 'ignored.py').write_text('ignored')
            self.assertEqual(len(runner.snapshot(root)), 1)

    def test_cli_passes_script_arguments_and_accepts_old_script_flag(self):
        for prefix in ([], ['--script']):
            argv = ['run_blender.py', *prefix, 'tools/load_character.py', '--', '--height', '2.1']
            with patch.object(runner.sys, 'argv', argv), patch.object(runner, 'update_open_blender', return_value=True) as update:
                runner.main()
            payload = update.call_args.args[0]
            self.assertEqual(payload['script_args'], ['--height', '2.1'])
            self.assertEqual(Path(payload['script']).name, 'load_character.py')

    def test_startup_uses_same_payload_as_existing_window(self):
        payload = {'script': '/tmp/example.py', 'keep_scene': False, 'script_args': ['--height', '2']}
        with patch.object(runner, 'find_blender', return_value='/opt/blender/blender'), patch.object(runner.subprocess, 'Popen') as popen, contextlib.redirect_stdout(io.StringIO()):
            runner.launch_blender(payload)
        command = popen.call_args.args[0]
        self.assertEqual(json.loads(command[-1]), payload)
        self.assertEqual(command[command.index('--python') + 1], str(runner.RUNNER))

    def test_watch_debounces_and_retries_after_script_error(self):
        original, changed, fixed = {'a': b'1'}, {'a': b'2'}, {'a': b'3'}
        with patch.object(runner, 'snapshot', side_effect=[changed, changed, fixed, fixed]), patch.object(runner.time, 'monotonic', side_effect=[0, 1, 2, 3, 4]), patch.object(runner.time, 'sleep', side_effect=[None, None, None, None, KeyboardInterrupt]), patch.object(runner, 'update_open_blender', side_effect=[runner.ScriptError('syntax error'), True]) as update, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                runner.watch({'project_root': '/tmp'}, original, 9876, 30, 0.5)
        self.assertEqual(update.call_count, 2)

    def test_settings_write_preserves_other_source_and_suppresses_feedback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.py'
            path.write_text('"""Coordinates: é."""\nHUMAN = {"x": 0}\nOTHER = 42\n# keep me\n')
            before = runner.snapshot(path.parent)
            _, digest = runner.read_settings(path, 'HUMAN')
            runner.save_settings(path, 'HUMAN', {'x': 3}, digest)
            self.assertIn('OTHER = 42\n# keep me', path.read_text())
            self.assertFalse(runner.needs_rebuild(before, runner.snapshot(path.parent)))
            before = runner.snapshot(path.parent)
            path.write_text(path.read_text().replace("'x': 3", "'x': 4"))
            self.assertTrue(runner.needs_rebuild(before, runner.snapshot(path.parent)))

    def test_sync_does_not_overwrite_an_editor_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.py'
            path.write_text('HUMAN = {"x": 0}\n')
            _, digest = runner.read_settings(path, 'HUMAN')
            edited = 'HUMAN = {"x": 9}\n'
            path.write_text(edited)
            with self.assertRaisesRegex(ValueError, 'changed in the editor'):
                runner.save_settings(path, 'HUMAN', {'x': 3}, digest)
            self.assertEqual(path.read_text(), edited)


if __name__ == '__main__':
    unittest.main()
