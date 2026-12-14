"""Verify Y-Bot assembly and independent X/Y rebuilds using the local assets."""

from pathlib import Path
import runpy
import unittest

try:
    import bpy
except ImportError:
    bpy = None

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path('/mnt/HDD/Animation Workflow/Blender/Characters')


@unittest.skipUnless(bpy is not None, 'requires Blender Python')
class YBotTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / 'assets/characters/ybot.blend').is_file(), 'requires baked Y-Bot asset')
    def test_full_character_skinning_and_repeatable_builder(self):
        namespace = runpy.run_path(str(ROOT / 'code/create_ybot.py'))
        create = namespace['create_ybot']
        try:
            bot = create()
            meshes = [obj for objects in bot.built.values() for obj in objects]
            self.assertEqual(len(bot.built), 19)
            self.assertEqual(len(bot.rig.data.bones), 65)
            source_collection = next(c for c in bot.collection.children if c.hide_viewport)
            self.assertTrue(source_collection.hide_render)
            self.assertEqual(sum(len(o.data.vertices) for o in meshes),
                             sum(len(o.data.vertices) for o in source_collection.objects if o.type == 'MESH'))
            for obj in meshes:
                self.assertTrue(obj.visible_get())
                self.assertTrue(obj.data.uv_layers)
                self.assertTrue(obj.data.materials)
                self.assertTrue(any(m.type == 'ARMATURE' and m.object == bot.rig for m in obj.modifiers))
            part = bot.built['left_upper_arm'][0]
            def positions():
                evaluated = part.evaluated_get(bpy.context.evaluated_depsgraph_get())
                return [evaluated.matrix_world @ vertex.co for vertex in evaluated.data.vertices]
            before = positions()
            bone = next(b for b in bot.rig.pose.bones if b.name.rsplit(':', 1)[-1] == 'LeftArm')
            bone.rotation_mode = 'XYZ'
            bone.rotation_euler.z = .5
            bpy.context.view_layer.update()
            self.assertGreater(max((a-b).length for a,b in zip(before, positions())), .01)
            bot = create(height=2.0, location=(1, 0, 0))
            meshes = [obj for objects in bot.built.values() for obj in objects]
            lower, upper = namespace['world_bounds'](meshes)
            self.assertAlmostEqual(lower.z, 0, places=5)
            self.assertAlmostEqual(upper.z - lower.z, 2, places=5)
            self.assertAlmostEqual((lower.x + upper.x) / 2, 1, places=5)
            self.assertEqual(len([c for c in bpy.data.collections if c.get('created_by_ybot_builder')]), 1)
        finally:
            namespace['remove_previous_ybot']()

    @unittest.skipUnless(all((ASSETS / f'{name}-Bot/{name} Bot.fbx').is_file() for name in ('X', 'Y')),
                         'requires both bot assets')
    def test_ybot_rebuild_preserves_xbot(self):
        from components.character_builder import create_bot, remove_previous_bot
        try:
            xbot = create_bot('X', location=(-1.5, 0, 0))
            original_rig = xbot.rig.as_pointer()
            create_bot('Y', location=(1.5, 0, 0))
            create_bot('Y', height=2.0, location=(1.5, 0, 0))
            self.assertEqual(bpy.data.objects['XBot_Rig'].as_pointer(), original_rig)
            self.assertEqual(len([o for o in bpy.context.scene.objects if o.type == 'ARMATURE']), 2)
        finally:
            remove_previous_bot('X')
            remove_previous_bot('Y')
