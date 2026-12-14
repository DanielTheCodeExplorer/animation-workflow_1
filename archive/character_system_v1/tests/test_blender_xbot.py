"""Verify the complete original X-Bot assembly inside Blender with local assets."""

from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest

try:
    import bpy
except ImportError:
    bpy = None

ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT / 'assets/characters/xbot.blend'


@unittest.skipUnless(bpy is not None, 'requires Blender Python')
class XBotTests(unittest.TestCase):
    def test_joint_names_for_both_bot_families(self):
        from components.humanoid_components import is_joint_mesh
        for name in ('Alpha_Joints', 'Beta_Joints', 'Beta_Joints.001', 'mixamorig:Beta_Joints'):
            self.assertTrue(is_joint_mesh(SimpleNamespace(name=name)))
        self.assertFalse(is_joint_mesh(SimpleNamespace(name='Beta_Surface')))

    @unittest.skipUnless(ASSET.is_file(), 'requires baked X-Bot asset')
    def test_full_body_skinning_and_repeatable_builder(self):
        namespace = runpy.run_path(str(ROOT / 'code' / 'create_xbot.py'))
        create = namespace['create_xbot']
        try:
            bot = create()
            meshes = [obj for objects in bot.built.values() for obj in objects]
            self.assertEqual(len(bot.built), 19)
            self.assertEqual(len(meshes), 33)
            self.assertEqual(len(bot.rig.data.bones), 65)
            self.assertEqual(sum(len(obj.data.vertices) for obj in meshes), 24746)
            for obj in meshes:
                self.assertTrue(obj.visible_get())
                self.assertTrue(obj.data.uv_layers)
                self.assertTrue(obj.data.materials)
                self.assertTrue(any(m.type == 'ARMATURE' and m.object == bot.rig for m in obj.modifiers))
            part = bot.built['left_upper_arm'][0]
            def vertices():
                evaluated = part.evaluated_get(bpy.context.evaluated_depsgraph_get())
                return [evaluated.matrix_world @ vertex.co for vertex in evaluated.data.vertices]
            before = vertices()
            bone = next(b for b in bot.rig.pose.bones if b.name.rsplit(':', 1)[-1] == 'LeftArm')
            bone.rotation_mode = 'XYZ'
            bone.rotation_euler.z = .5
            bpy.context.view_layer.update()
            self.assertGreater(max((a-b).length for a,b in zip(before, vertices())), .01)
            materials_before = len(bpy.data.materials)
            bot = create(height=2.0, location=(1,0,0))
            self.assertEqual(len(bpy.data.materials), materials_before)
            meshes = [obj for objects in bot.built.values() for obj in objects]
            lower, upper = namespace['world_bounds'](meshes)
            self.assertAlmostEqual(lower.z, 0, places=5)
            self.assertAlmostEqual(upper.z - lower.z, 2, places=5)
            self.assertAlmostEqual((lower.x + upper.x) / 2, 1, places=5)
            self.assertEqual(len([c for c in bpy.data.collections if c.get('created_by_xbot_builder')]), 1)
        finally:
            namespace['remove_previous_xbot']()


if __name__ == '__main__':
    unittest.main()
