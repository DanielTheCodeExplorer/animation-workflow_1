"""Append the Hunyuan pair to the open comparison and frame all four rigs."""

import json
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent


def append_rig(spec, x):
    name = spec['name']
    scene = bpy.context.scene
    if name+'-rig' in scene.objects:
        return scene.objects[name+'-rig']
    path = (HERE/spec['output']).resolve(strict=True)
    with bpy.data.libraries.load(str(path), link=False) as (source, target):
        if name not in source.collections:
            raise ValueError(f'Missing collection {name} in {path}')
        target.collections = [name]
    collection = target.collections[0]
    rig = next(o for o in collection.all_objects if o.type == 'ARMATURE')
    scene.collection.children.link(collection)
    rig.location.x = x
    return rig


def add_caption(rig, caption):
    name = rig.name+' caption'
    if name in bpy.context.scene.objects:
        return
    font = bpy.data.curves.new(name, 'FONT')
    font.body = caption
    font.align_x = 'CENTER'
    font.align_y = 'CENTER'
    font.size = .082
    label = bpy.data.objects.new(name, font)
    bpy.context.scene.collection.objects.link(label)
    label.location = (rig.location.x, 0, 2.03)
    label.rotation_euler = (1.5707963, 0, 0)
    label.hide_select = True


def main():
    scene = bpy.context.scene
    references = [scene.objects[f'cel-shaded-{label}-rig'] for label in ('female','male')]
    batch = json.loads((HERE/'hunyuan.json').read_text())
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    generated = [append_rig(spec, x) for spec,x in zip(batch, (-1.31,1.31), strict=True)]
    bpy.ops.object.select_all(action='DESELECT')
    for rig in references + generated:
        add_caption(rig, 'Hunyuan' if rig in generated else 'Reference')
        rig.select_set(True)
        rig.show_in_front = True
        rig.data.display_type = 'STICK'
    bpy.context.view_layer.objects.active = generated[0]
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='DESELECT')
    if scene.camera and scene.camera.data.type == 'ORTHO':
        scene.camera.data.ortho_scale = 3.85
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.overlay.show_bones = True
            space.overlay.show_overlays = True
            space.overlay.show_extras = False
            view = space.region_3d
            view.view_location = (0,0,1.02)
            view.view_rotation = Vector((0,-1,.025)).to_track_quat('Z','Y')
            view.view_perspective = 'ORTHO'
            view.view_distance = max(2.75, 1.61*area.width/max(area.height,1))
            area.tag_redraw()
    bpy.context.view_layer.update()
    print('Comparison ready in Pose Mode')


if __name__ == '__main__':
    main()
