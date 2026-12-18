"""Portable profile/schema and runner JSON tests without Blender."""

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from workflow.characters.profiles import default_profile, read_profile, validate_profile, write_profile
import run_blender as runner


class ProfileTests(unittest.TestCase):
    def test_character_ids_and_component_names_are_not_whitelisted(self):
        data = read_profile(default_profile('xbot'))
        data['character_id'] = 'new_actor_2026'
        data['display_name'] = 'New Actor'
        data['components']['custom_outer_shell'] = data['components'].pop('head')
        self.assertIs(validate_profile(data), data)

    def test_both_profiles_reference_complete_local_assets(self):
        for name, meshes in [('xbot', 33), ('ybot', 35)]:
            path = default_profile(name)
            data = read_profile(path)
            asset = (path.parent / data['asset']['file']).resolve()
            self.assertFalse(Path(data['asset']['file']).is_absolute())
            self.assertEqual(hashlib.sha256(asset.read_bytes()).hexdigest(), data['asset']['sha256'])
            self.assertEqual(data['metadata']['meshes'], meshes)
            self.assertEqual(len(data['skeleton']['bones']), 65)
            self.assertEqual(len(data['pose']), 65)
            self.assertEqual(len(data['components']), 19)

    def test_invalid_bone_parent_and_nonfinite_size_are_rejected(self):
        data = read_profile(default_profile('xbot'))
        invalid = copy.deepcopy(data)
        next(iter(invalid['skeleton']['bones'].values()))['parent'] = 'Missing'
        with self.assertRaisesRegex(ValueError, 'missing parent'):
            validate_profile(invalid)
        invalid = copy.deepcopy(data)
        invalid['height'] = float('nan')
        with self.assertRaisesRegex(ValueError, 'positive and finite'):
            validate_profile(invalid)

    def test_profiles_write_roundtrip_and_json_edits_are_watched(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profile.json'
            data = read_profile(default_profile('ybot'))
            write_profile(path, data)
            self.assertEqual(read_profile(path), data)
            before = runner.snapshot(path.parent)
            data['height'] = 2.1
            write_profile(path, data)
            self.assertTrue(runner.needs_rebuild(before, runner.snapshot(path.parent)))

    def test_runner_accepts_profile_with_project_wide_watch_root(self):
        path = default_profile('ybot')
        with patch.object(runner.sys, 'argv', ['run_blender.py', str(path)]), patch.object(runner, 'update_open_blender', return_value=True) as update:
            runner.main()
        payload = update.call_args.args[0]
        self.assertEqual(payload['script'], str(path))
        self.assertEqual(Path(payload['project_root']), Path(runner.__file__).parent)
