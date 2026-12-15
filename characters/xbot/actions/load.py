"""Extract an FBX action without leaving another character in the scene."""

from pathlib import Path

import bpy


FOLDER = Path(__file__).resolve().parent


def load_action(name, rig):
    """Return a cached action or import it once from this character's folder."""
    if name not in ('idle', 'walk'):
        raise ValueError('X-Bot currently supports idle and walk')
    action_name = f'xbot.{name}'
    existing = bpy.data.actions.get(action_name)
    if existing is not None:
        if existing.get('xbot_source') != str(FOLDER / f'{name}.fbx'):
            raise ValueError(f'Action name is already in use: {action_name}')
        return existing
    if bpy.context.mode != 'OBJECT':
        raise ValueError('Switch to Object Mode before importing actions')

    scene = bpy.context.scene
    timing = (scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end, scene.frame_current)
    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    # Only clean up data introduced by this import, never unrelated scene data.
    blocks = [bpy.data.objects, bpy.data.actions, bpy.data.meshes,
              bpy.data.armatures, bpy.data.materials, bpy.data.images]
    before = [set(block) for block in blocks]
    action = None
    try:
        bpy.ops.import_scene.fbx(filepath=str(FOLDER / f'{name}.fbx'), use_anim=True)
        rigs = [o for o in set(bpy.data.objects) - before[0] if o.type == 'ARMATURE']
        if len(rigs) != 1 or not rigs[0].animation_data or not rigs[0].animation_data.action:
            raise ValueError(f'{name}.fbx must contain one animated rig')
        source = rigs[0]
        if set(source.data.bones.keys()) != set(rig.data.bones.keys()):
            raise ValueError(f'{name}.fbx needs bone mapping before it can drive X-Bot')
        action = source.animation_data.action
        if len(action.slots) != 1:
            raise ValueError(f'{name}.fbx must contain one action slot')
        action.name = action_name
        action['xbot_source'] = str(FOLDER / f'{name}.fbx')
        action.use_fake_user = True
        return action
    finally:
        for obj in set(bpy.data.objects) - before[0]:
            bpy.data.objects.remove(obj, do_unlink=True)
        for block, original in zip(blocks[1:], before[1:]):
            for item in set(block) - original:
                if item.users == 0:
                    block.remove(item)
        scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end = timing[:4]
        scene.frame_set(timing[4])
        for obj in list(bpy.context.selected_objects):
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
