"""Reusable empty scene setup, called by animation/base_scene.py.

Edit the settings below, then rerun to update the same camera and light.
Saving the .blend project is a separate action.
"""

import bpy
from mathutils import Vector


# Scene settings
FPS = 30
START_FRAME = 1
END_FRAME = 250
CAMERA_POSITION = (4, -6, 3)
CAMERA_TARGET = (0, 0, 1)
LIGHT_POSITION = (2, -3, 5)
LIGHT_ENERGY = 1000
LIGHT_SIZE = 4


def get_or_create_object(scene, name, object_type):
    """Reuse the named object so rerunning never adds duplicate setup objects."""
    owner = bpy.data.objects.get(name)
    if owner is not None and owner.users_scene and name not in scene.objects:
        name = scene.name + '.' + name
    obj = scene.objects.get(name)
    if obj is not None:
        if obj.type != object_type:
            raise ValueError(f'{name} must be a {object_type}, but is a {obj.type}')
        return obj
    existing = bpy.data.objects.get(name)
    if existing is not None:
        if existing.users_scene or existing.type != object_type:
            raise ValueError(f'{name} belongs to another scene or has the wrong type')
        scene.collection.objects.link(existing)
        return existing
    data = (bpy.data.cameras.new(name) if object_type == 'CAMERA'
            else bpy.data.lights.new(name, type='AREA'))
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


def setup_scene():
    scene = bpy.context.scene
    camera = get_or_create_object(scene, 'Camera', 'CAMERA')
    light = get_or_create_object(scene, 'Light', 'LIGHT')

    # Only the first setup removes the startup cube. Later components stay put.
    if not scene.get('base_scene_initialized'):
        cube = scene.objects.get('Cube')
        if cube is not None:
            bpy.data.objects.remove(cube, do_unlink=True)

    scene.render.fps = FPS
    scene.render.fps_base = 1
    scene.frame_start = START_FRAME
    scene.frame_end = END_FRAME
    camera.location = CAMERA_POSITION
    camera.rotation_euler = (Vector(CAMERA_TARGET) - camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    light.data.type = 'AREA'
    light.location = LIGHT_POSITION
    light.rotation_euler = (Vector(CAMERA_TARGET) - light.location).to_track_quat('-Z', 'Y').to_euler()
    light.data.energy = LIGHT_ENERGY
    light.data.shape = 'DISK'
    light.data.size = LIGHT_SIZE
    scene['base_scene_initialized'] = True
    print(f'Base scene ready: {len(scene.objects)} objects, {FPS} fps, frames {START_FRAME}–{END_FRAME}.')


if __name__ == '__main__':
    setup_scene()
