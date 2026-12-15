"""Build and display the two cel-shaded characters in their own Blender scene."""

from pathlib import Path
import math

import bpy
from mathutils import Vector, Quaternion
from characters.cel_shaded.build import build_character, color


def main():
    name='Cel-shaded Characters'
    if bpy.data.scenes.get(name):
        raise RuntimeError('The showcase already exists. Use that scene to edit the characters.')
    for screen in bpy.data.screens:
        if screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
            break
    scene=bpy.data.scenes.new(name)
    bpy.context.window.scene=scene
    scene.render.engine='BLENDER_EEVEE'
    scene.render.resolution_x=1400
    scene.render.resolution_y=1100
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.view_settings.view_transform='Standard'
    scene.world=bpy.data.worlds.new('Warm studio background')
    scene.world.use_nodes=True
    background=next(n for n in scene.world.node_tree.nodes if n.type=='BACKGROUND')
    background.inputs['Color'].default_value=color('D8CAB9')
    background.inputs['Strength'].default_value=.35
    for female,x in ((True,-.48),(False,.48)):
        collection,root,rig=build_character(female)
        root.location.x=x
        root['character_design']='cel-shaded female' if female else 'cel-shaded male'
    # A separate staging collection keeps presentation objects out of character assets.
    bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.012))
    floor=bpy.context.object
    floor.name='Studio floor'
    material=bpy.data.materials.new('Warm matte floor')
    material.use_nodes=True
    shader=next(n for n in material.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    shader.inputs['Base Color'].default_value=color('C9BAA6')
    shader.inputs['Roughness'].default_value=.9
    floor.data.materials.append(material)
    for name,position,energy,size in [('Key',(-3,-4,6),1100,5),('Fill',(4,-1,3),180,4)]:
        data=bpy.data.lights.new(name,'AREA')
        data.energy=energy
        data.shape='DISK'
        data.size=size
        obj=bpy.data.objects.new(name,data)
        scene.collection.objects.link(obj)
        obj.location=position
        obj.rotation_euler=(Vector((0,0,1))-obj.location).to_track_quat('-Z','Y').to_euler()
    camera=bpy.data.objects.new('Character showcase camera',bpy.data.cameras.new('Character showcase camera'))
    scene.collection.objects.link(camera)
    camera.location=(0,-6,2.3)
    camera.rotation_euler=(Vector((0,0,.98))-camera.location).to_track_quat('-Z','Y').to_euler()
    camera.data.type='ORTHO'
    camera.data.ortho_scale=2.75
    scene.camera=camera
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_perspective='CAMERA'
                area.spaces.active.shading.type='RENDERED'
    scene.frame_set(1)
    bpy.context.view_layer.update()
    print('Built both characters in the Cel-shaded Characters scene.')


if __name__=='__main__':
    main()
