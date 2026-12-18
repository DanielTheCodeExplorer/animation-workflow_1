"""Generic character loading/saving and source-adapter integration checks."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    import bpy
except ImportError:
    bpy = None

from workflow.characters.profiles import default_profile, read_profile, write_profile


@unittest.skipUnless(bpy is not None, 'requires Blender Python')
class CharacterAssetTests(unittest.TestCase):
    def tearDown(self):
        from workflow.characters.scene import remove_character
        for instance in ('xbot','ybot','hero_one','hero_two','custom_creature'):
            remove_character(instance)

    def test_existing_examples_load_with_no_source_adapter(self):
        from workflow.characters.loading import load_character
        with patch('importlib.import_module', side_effect=AssertionError('Loading must not import a source adapter')):
            for character_id in ('xbot','ybot'):
                data = read_profile(default_profile(character_id))
                character = load_character(default_profile(character_id))
                self.assertEqual(len(character.parts), data['metadata']['regions'])
                self.assertEqual(len(character.rig.data.bones), len(data['skeleton']['bones']))
                meshes = {o for group in character.parts.values() for o in group}
                self.assertEqual(sum(len(o.data.vertices) for o in meshes), data['metadata']['vertices'])
                self.assertTrue(all(o.visible_get() for o in meshes))

    def test_saved_asset_fidelity(self):
        from workflow.characters.loading import load_character
        path = default_profile('xbot')
        data = read_profile(path)
        with bpy.data.libraries.load(str(path.parent/data['asset']['file']), link=False) as (_, requested):
            requested.collections = [data['asset']['collection']]
        reference = requested.collections[0]
        bpy.context.scene.collection.children.link(reference)
        bpy.context.view_layer.update()
        def snapshot(collection):
            result = {}
            for obj in collection.all_objects:
                if obj.type == 'MESH' and obj.get('character_component'):
                    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
                    result[obj['character_object_id']] = [evaluated.matrix_world @ v.co for v in evaluated.data.vertices]
            return result
        before = snapshot(reference)
        after = snapshot(load_character(path).collection)
        self.assertEqual(before.keys(),after.keys())
        self.assertLess(max((a-b).length for key in before for a,b in zip(before[key],after[key])),1e-5)

    def test_profile_pose_and_visibility_save_roundtrip(self):
        from workflow.characters.loading import load_character, save_current_profile
        data = read_profile(default_profile('ybot'))
        data['asset']['file'] = str((default_profile('ybot').parent/data['asset']['file']).resolve())
        data['height'] = 2
        data['object']['location'] = [2,0,0]
        bone = data['roles']['left_upper_arm']
        data['pose'][bone].update(rotation_mode='XYZ',rotation=[0,0,.3])
        data['components']['head']['visible'] = False
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json'
            write_profile(path,data)
            character=load_character(path)
            self.assertAlmostEqual(character.root.location.x,2)
            self.assertAlmostEqual(character.rig.pose.bones[bone].rotation_euler.z,.3,places=6)
            self.assertTrue(all(o.hide_get() for o in character.parts['head']))
            character.root.location.x=3
            character.rig.pose.bones[bone].rotation_euler.z=.6
            save_current_profile(path)
            character=load_character(path)
            self.assertAlmostEqual(character.root.location.x,3)
            self.assertAlmostEqual(character.rig.pose.bones[bone].rotation_euler.z,.6,places=6)

    def test_two_instances_are_independent(self):
        from workflow.characters.loading import load_character
        from workflow.characters.scene import remove_character
        path=default_profile('xbot')
        first=load_character(path,instance_id='hero_one')
        original=first.rig.as_pointer()
        load_character(path,location=(2,0,0),instance_id='hero_two')
        load_character(path,height=2,instance_id='hero_two')
        self.assertEqual(first.rig.as_pointer(),original)
        remove_character('hero_two')
        self.assertEqual(first.rig.as_pointer(),original)

    def test_runner_executes_profile_without_character_name_logic(self):
        import run_blender
        run_blender.run_script(default_profile('ybot'),project_root=Path(run_blender.__file__).parent)
        self.assertIn('ybot.rig',bpy.context.scene.objects)
        self.assertNotIn('Cube',bpy.context.scene.objects)

    def test_prepare_and_load_a_third_rig_with_arbitrary_bones(self):
        from workflow.characters.preparation import bake_character
        from workflow.characters.loading import load_character
        # No Mixamo names or fixed bone count: a new source with its own mapping.
        collection=bpy.data.collections.new('UnusualSource')
        bpy.context.scene.collection.children.link(collection)
        rig=bpy.data.objects.new('UnusualRig',bpy.data.armatures.new('UnusualSkeleton'))
        collection.objects.link(rig)
        bpy.context.view_layer.objects.active=rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode='EDIT')
        parent=None
        for i,name in enumerate(('Foundation','SegmentA','TipMarker')):
            bone=rig.data.edit_bones.new(name)
            bone.head=(0,0,i)
            bone.tail=(0,0,i+1)
            bone.parent=parent
            parent=bone
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,1))
        mesh=bpy.context.object
        mesh.name='BodyMesh'
        mesh.scale=(.5,.5,2)
        collection.objects.link(mesh)
        for old in list(mesh.users_collection):
            if old!=collection:
                old.objects.unlink(mesh)
        weights=mesh.vertex_groups.new(name='Foundation')
        weights.add(list(range(len(mesh.data.vertices))),1,'REPLACE')
        modifier=mesh.modifiers.new('Skin','ARMATURE')
        modifier.object=rig
        bpy.context.view_layer.update()
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            library=folder/'original.blend'
            bpy.data.libraries.write(str(library),{collection},compress=True)
            source=dict(character_id='custom_creature',display_name='Custom Creature',adapter='blend',
                        file='original.blend',collection=collection.name,rig=rig.name,
                        components={'main_shell':['BodyMesh']},roles={'pelvis':'Foundation'},height=2.4)
            (folder/'source.json').write_text(json.dumps(source))
            try:
                bake_character(folder/'source.json',destination=folder/'bundle')
                character=load_character(folder/'bundle/profile.json')
                self.assertEqual(set(character.rig.data.bones.keys()),{'Foundation','SegmentA','TipMarker'})
                self.assertEqual(set(character.parts),{'main_shell'})
                self.assertEqual(character.character_id,'custom_creature')
                # Ensure its skin still responds, not merely that the data loaded.
                body=character.parts['main_shell'][0]
                def positions():
                    evaluated=body.evaluated_get(bpy.context.evaluated_depsgraph_get())
                    return [evaluated.matrix_world @ v.co for v in evaluated.data.vertices]
                before=positions()
                character.rig.pose.bones['Foundation'].rotation_mode='XYZ'
                character.rig.pose.bones['Foundation'].rotation_euler.z=.5
                bpy.context.view_layer.update()
                self.assertGreater(max((a-b).length for a,b in zip(before,positions())),.01)
                # Prepare the same unfamiliar rig through the generic FBX path,
                # while its original names still exist and cause suffixes.
                for obj in list(bpy.context.selected_objects):
                    obj.select_set(False)
                rig.select_set(True)
                mesh.select_set(True)
                bpy.context.view_layer.objects.active=rig
                bpy.ops.export_scene.fbx(filepath=str(folder/'original.fbx'), use_selection=True,
                                         add_leaf_bones=False, bake_anim=False)
                source.update(adapter='fbx', file='original.fbx')
                (folder/'source_fbx.json').write_text(json.dumps(source))
                bake_character(folder/'source_fbx.json', destination=folder/'fbx_bundle')
                character=load_character(folder/'fbx_bundle/profile.json')
                self.assertEqual(len(character.rig.data.bones),3)
                self.assertEqual(set(character.parts),{'main_shell'})
            finally:
                for obj in list(collection.objects):
                    bpy.data.objects.remove(obj,do_unlink=True)
                bpy.data.collections.remove(collection)
