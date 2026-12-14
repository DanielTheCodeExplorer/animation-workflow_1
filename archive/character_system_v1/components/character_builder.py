"""Shared complete-character assembly for the original X-Bot and Y-Bot assets."""

import argparse
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

from .humanoid_components import CHARACTER_ROOT, get_component, load_bot, source_path


def normalize_name(name):
    name = name.upper()
    if name not in ("X", "Y"):
        raise ValueError("Choose X or Y")
    return name


def remove_previous_bot(name):
    """Replace only this bot builder's collections in the active scene."""
    name = normalize_name(name)
    marker = f"created_by_{name.lower()}bot_builder"
    owned = [collection for collection in bpy.context.scene.collection.children_recursive
             if collection.get(marker)]
    for collection in owned:
        collections = [collection, *collection.children_recursive]
        objects = list(collection.all_objects)
        datablocks = {obj.data for obj in objects if obj.data is not None}
        materials = {material for obj in objects if obj.type == "MESH"
                     for material in obj.data.materials if material is not None}
        for obj in objects:
            bpy.data.objects.remove(obj, do_unlink=True)
        for child in collections:
            bpy.data.collections.remove(child)
        unused = [block for block in datablocks if block.users == 0]
        if unused:
            bpy.data.batch_remove(ids=unused)
        unused_materials = [material for material in materials if material.users == 0]
        if unused_materials:
            bpy.data.batch_remove(ids=unused_materials)
    # The runner may already have removed the old scene before this builder runs.
    for material in list(bpy.data.materials):
        if material.get(marker) and material.users == 0:
            bpy.data.materials.remove(material)


def world_bounds(objects):
    points = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    if not points:
        raise ValueError("The bot has no visible component geometry")
    return (Vector(tuple(min(point[axis] for point in points) for axis in range(3))),
            Vector(tuple(max(point[axis] for point in points) for axis in range(3))))


def create_bot(name, height=1.8, location=(0, 0, 0), root=CHARACTER_ROOT):
    """Build every bot component, preserving materials, UVs and skin weights.

    Height is in Blender units; location is the character's ground-center anchor.
    The original imported meshes stay hidden as component sources.
    """
    name = normalize_name(name)
    label = f"{name}Bot"
    marker = f"created_by_{name.lower()}bot_builder"
    if not math.isfinite(height) or height <= 0:
        raise ValueError("Height must be positive and finite")
    if len(location) != 3 or not all(math.isfinite(value) for value in location):
        raise ValueError("Location must contain three finite coordinates")
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    # Resolve the source before replacing an existing character.
    source_path(name, Path(root))
    remove_previous_bot(name)
    bot = load_bot(name, root=Path(root))
    bot.collection[marker] = True
    for obj in bot.collection.all_objects:
        if obj.type == "MESH":
            for material in obj.data.materials:
                if material is not None:
                    material[marker] = True
    try:
        meshes = get_component(bot, "all")
        bpy.context.view_layer.update()
        lower, upper = world_bounds(meshes)
        original_height = upper.z - lower.z
        if original_height <= 0:
            raise ValueError(f"The imported {name}-Bot has zero height")

        # A common parent transforms both rig and geometry together, preserving
        # FBX bind matrices instead of scaling individual skinned body parts.
        members = set(bot.collection.all_objects)
        anchor = bpy.data.objects.new(label, None)
        bot.collection.objects.link(anchor)
        anchor.empty_display_size = height * 0.1
        offset = Matrix.Translation(Vector((-(lower.x + upper.x) / 2,
                                             -(lower.y + upper.y) / 2, -lower.z)))
        for obj in members:
            if obj.parent not in members:
                matrix = obj.matrix_world.copy()
                obj.parent = anchor
                obj.matrix_world = offset @ matrix
        anchor.scale = (height / original_height,) * 3
        anchor.location = location

        bot.rig.name = f"{label}_Rig"
        bot.rig.show_in_front = True
        bot.collection.name = f"{label} Character"
        for component, objects in bot.built.items():
            for obj in objects:
                obj[f"{name.lower()}bot_component"] = component
                obj.hide_render = False
                obj.hide_set(False)
        bpy.context.view_layer.update()

        for obj in list(bpy.context.selected_objects):
            obj.select_set(False)
        bot.rig.select_set(True)
        bpy.context.view_layer.objects.active = bot.rig
        print(f"Created full {name}-Bot: {len(bot.built)} body regions, "
              f"{len(meshes)} meshes, {len(bot.rig.data.bones)} bones, height {height:g}")
        return bot
    except Exception:
        remove_previous_bot(name)
        raise


def frame_character(bot):
    """Frame the assembled body in available 3D views, including headless-safe use."""
    meshes = [obj for objects in bot.built.values() for obj in objects]
    lower, upper = world_bounds(meshes)
    center = (lower + upper) / 2
    distance = max(upper - lower) * 1.8
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                if view:
                    view.view_location = center
                    view.view_distance = distance



def run_bot_cli(name, script_file):
    name = normalize_name(name)
    parser = argparse.ArgumentParser(description=f"Assemble the complete rigged {name}-Bot character")
    parser.add_argument("--height", type=float, default=1.8)
    parser.add_argument("--location", type=float, nargs=3, default=(0, 0, 0), metavar=("X", "Y", "Z"))
    parser.add_argument("--character-root", type=Path, default=CHARACTER_ROOT)
    # The project runner supplies script arguments; Text Editor runs have none.
    argv = sys.argv[1:] if Path(sys.argv[0]).resolve() == Path(script_file).resolve() else []
    args = parser.parse_args(argv)
    bot = create_bot(name, height=args.height, location=args.location, root=args.character_root)
    frame_character(bot)
    return bot
