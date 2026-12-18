"""Render one imported asset in background Blender for its preview.png."""

import argparse
import os
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector


def preview(model, output, collection=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if model.suffix.lower() == '.blend':
        with bpy.data.libraries.load(str(model), link=False) as (source, target):
            target.collections = [collection] if collection else list(source.collections)
        for item in target.collections:
            scene.collection.children.link(item)
    elif model.suffix.lower() == '.fbx':
        bpy.ops.import_scene.fbx(filepath=str(model), use_custom_props=False)
    else:
        bpy.ops.import_scene.gltf(filepath=str(model))
    bpy.context.view_layer.update()
    meshes = [obj for obj in scene.objects
              if obj.type == 'MESH' and not obj.hide_render and obj.visible_get()]
    if not meshes:
        # Animation-only FBXs get a skeleton thumbnail at their first frame.
        for rig in tuple(scene.objects):
            if rig.type != 'ARMATURE':
                continue
            for bone in rig.pose.bones:
                start, end = (rig.matrix_world @ point for point in (bone.head,bone.tail))
                if (end-start).length < .001:
                    continue
                bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=.012,
                    depth=(end-start).length, location=(start+end)/2)
                obj = bpy.context.object
                obj.rotation_euler = (end-start).to_track_quat('Z','Y').to_euler()
                meshes.append(obj)
    if not meshes:
        raise ValueError('The asset contains no meshes')
    graph = bpy.context.evaluated_depsgraph_get()
    for obj in meshes:
        world = obj.matrix_world.copy()
        data = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
        obj.modifiers.clear()
        obj.constraints.clear()
        obj.parent = None
        obj.data = data
        obj.matrix_world = world
        obj.hide_set(False)
    for obj in tuple(scene.objects):
        if obj not in meshes:
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.context.view_layer.update()
    points = [obj.matrix_world @ Vector(point) for obj in meshes for point in obj.bound_box]
    low = Vector([min(point[i] for point in points) for i in range(3)])
    high = Vector([max(point[i] for point in points) for i in range(3)])
    extent = max(high-low)
    if extent <= 0:
        raise ValueError('The asset has no volume')
    transform = Matrix.Scale(2/extent, 4) @ Matrix.Translation(-(low+high)/2)
    clay = bpy.data.materials.new('Preview clay')
    clay.use_nodes = True
    shader = next(node for node in clay.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
    shader.inputs['Base Color'].default_value = (.48,.43,.36,1)
    shader.inputs['Roughness'].default_value = .8
    for obj in meshes:
        obj.matrix_world = transform @ obj.matrix_world
        obj.data.materials.clear()
        obj.data.materials.append(clay)
        for polygon in obj.data.polygons:
            polygon.use_smooth = True

    def place(data, position):
        obj = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(obj)
        obj.location = position
        obj.rotation_euler = (-obj.location).to_track_quat('-Z','Y').to_euler()
        return obj

    camera = place(bpy.data.cameras.new('Preview'), (2,-7,1.2))
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 2.65
    scene.camera = camera
    for position, energy, size in [((-3,-4,5),450,4), ((3,-2,1),140,3), ((1,3,3),400,3)]:
        light = place(bpy.data.lights.new('Softbox','AREA'), position)
        light.data.energy = energy
        light.data.size = size
    scene.world = bpy.data.worlds.new('Preview background')
    scene.world.use_nodes = True
    background = next(node for node in scene.world.node_tree.nodes if node.type == 'BACKGROUND')
    background.inputs['Color'].default_value = (.045,.055,.075,1)
    background.inputs['Strength'].default_value = .5
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = str(output)
    bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    if not bpy.app.background:
        raise RuntimeError('Use background Blender for asset previews')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--collection')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    preview(args.model.resolve(), args.output.resolve(), args.collection)
    sys.stdout.flush()
    sys.stderr.flush()
    # This worker writes no Blender project. Exit after the image is fully
    # written to avoid waiting for desktop audio teardown in headless sessions.
    os._exit(0)
