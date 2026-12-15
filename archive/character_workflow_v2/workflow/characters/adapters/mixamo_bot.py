"""Adapter for the segmented Mixamo robot source convention.

Its anatomical names, joint classification and connected-piece rules are
specific to this source family. Other rigs use the generic FBX/Blend adapters.
"""
from collections import defaultdict
from dataclasses import dataclass, field

import bmesh
import bpy
from .fbx import import_source as import_fbx
from ..scene import Character


SIDES = {"Left": "left", "Right": "right"}
SIDE_BONES = {
    "Shoulder": "chest",
    "Arm": "upper_arm",
    "ForeArm": "forearm",
    "UpLeg": "thigh",
    "Leg": "shin",
    "Foot": "foot",
}
CENTER_BONES = {
    "Hips": "pelvis",
    "Spine": "abdomen",
    "Spine1": "chest",
    "Spine2": "chest",
    "Neck": "neck",
    "Head": "head",
    "HeadTop_End": "head",
}
PARTS = ("head", "neck", "chest", "abdomen", "pelvis") + tuple(
    f"{side}_{part}"
    for side in SIDES.values()
    for part in ("upper_arm", "forearm", "hand", "thigh", "shin", "foot", "toes")
)
GROUPS = {"all": PARTS, "torso": ("chest", "abdomen", "pelvis")}
for side in SIDES.values():
    GROUPS[f"{side}_arm"] = tuple(
        f"{side}_{part}" for part in ("upper_arm", "forearm", "hand")
    )
    GROUPS[f"{side}_leg"] = tuple(
        f"{side}_{part}" for part in ("thigh", "shin", "foot", "toes")
    )


@dataclass
class Bot:
    name: str
    rig: bpy.types.Object
    collection: bpy.types.Collection
    # Each piece is a source mesh and a set of its original vertex indices.
    pieces: dict = field(default_factory=dict)
    built: dict = field(default_factory=dict)


def is_joint_mesh(obj):
    """Both X-Bot (Beta) and Y-Bot (Alpha) have separate joint meshes."""
    name = obj.name.rsplit(":", 1)[-1].split(".", 1)[0]
    return name.endswith("_Joints")

def connected_pieces(mesh):
    neighbors = [[] for _ in mesh.vertices]
    for edge in mesh.edges:
        a, b = edge.vertices
        neighbors[a].append(b)
        neighbors[b].append(a)

    remaining = set(range(len(mesh.vertices)))
    while remaining:
        pending = [remaining.pop()]
        piece = []
        while pending:
            index = pending.pop()
            piece.append(index)
            for other in neighbors[index]:
                if other in remaining:
                    remaining.remove(other)
                    pending.append(other)
        yield piece

def bone_region(name):
    if name in CENTER_BONES:
        return CENTER_BONES[name]
    for prefix, side in SIDES.items():
        if name.startswith(prefix):
            limb = name[len(prefix):]
            if limb.startswith("Hand"):
                return f"{side}_hand"
            if limb.startswith("Toe"):
                return f"{side}_toes"
            if limb in SIDE_BONES:
                part = SIDE_BONES[limb]
                return part if part == "chest" else f"{side}_{part}"
    return None

def assign_pieces(obj, rig, is_surface):
    mesh = obj.data
    parts = defaultdict(set)
    group_names = [group.name.rsplit(":", 1)[-1] for group in obj.vertex_groups]
    for piece in connected_pieces(mesh):
        weights = defaultdict(float)
        for index in piece:
            for influence in mesh.vertices[index].groups:
                if influence.weight > 0:
                    weights[group_names[influence.group]] += influence.weight
        if not weights:
            raise ValueError(f"Unweighted mesh piece in {obj.name}.")

        dominant = max(weights, key=weights.get)
        region = bone_region(dominant)
        if region is None:
            raise ValueError(f"Unsupported dominant bone {dominant!r} in {obj.name}.")

        if dominant == "Hips":
            # The belly plate overlaps hips and spine. The internal waist joint
            # is weighted to Hips even though it sits above the pelvis shell.
            spine_weight = sum(weights.get(bone, 0) for bone in ("Spine", "Spine1", "Spine2"))
            if not is_surface or spine_weight > 0.15 * sum(weights.values()):
                region = "abdomen"
        if not is_surface and dominant in ("LeftFoot", "RightFoot"):
            # The toe hinge is weighted to Foot in these files. Locate it
            # against the Foot and ToeBase bind positions to keep it with toes.
            bones = {bone.name.rsplit(":", 1)[-1]: bone for bone in rig.data.bones}
            side = "Left" if dominant == "LeftFoot" else "Right"
            center = sum((mesh.vertices[i].co for i in piece), mesh.vertices[piece[0]].co * 0)
            center = rig.matrix_world.inverted() @ (obj.matrix_world @ (center / len(piece)))
            ankle_distance = (center - bones[dominant].head_local).length_squared
            toe_distance = (center - bones[f"{side}ToeBase"].head_local).length_squared
            if toe_distance < ankle_distance:
                region = f"{SIDES[side]}_toes"

        parts[region].update(piece)
    return parts

def copy_piece(source, indices, name):
    # Copy the datablocks so deformation groups, rig binding, UVs and materials
    # stay intact. Delete only vertices outside this whole connected piece.
    mesh = source.data.copy()
    mesh.name = name
    normals = None
    if source.data.has_custom_normals:
        normals = [tuple(item.vector) for item in source.data.corner_normals]
        loop_ids = mesh.attributes.new("mixamo_source_corner", "INT", "CORNER")
        loop_ids.data.foreach_set("value", list(range(len(mesh.loops))))

    editable = bmesh.new()
    try:
        editable.from_mesh(mesh)
        bmesh.ops.delete(
            editable, geom=[vertex for vertex in editable.verts if vertex.index not in indices],
            context="VERTS",
        )
        editable.to_mesh(mesh)
    finally:
        editable.free()
    mesh.update()
    if normals is not None:
        loop_ids = mesh.attributes["mixamo_source_corner"]
        mapped_normals = [normals[item.value] for item in loop_ids.data]
        mesh.attributes.remove(loop_ids)
        mesh.normals_split_custom_set(mapped_normals)

    part = source.copy()
    part.data = mesh
    part.name = name
    return part

def get_component(bot, component):
    """Return the mesh objects for an anatomical part or group on the bot's rig."""
    component = component.lower().replace(" ", "_")
    names = GROUPS.get(component, (component,))
    if any(name not in bot.pieces for name in names):
        raise ValueError(f"Unknown component {component!r}. Choose from {', '.join((*PARTS, *GROUPS))}.")

    result = []
    for name in names:
        if name not in bot.built:
            collection = bpy.data.collections.new(name)
            bot.collection.children.link(collection)
            objects = []
            for source, indices in bot.pieces[name]:
                label = "joints" if is_joint_mesh(source) else "surface"
                piece = copy_piece(source, indices, f"{bot.name}_{name}_{label}")
                collection.objects.link(piece)
                objects.append(piece)
            bot.built[name] = tuple(objects)
        result.extend(bot.built[name])
    return tuple(result)

def import_source(source):
    imported = import_fbx(source)
    rig, collection = imported.rig, imported.collection
    indexed = defaultdict(list)
    meshes = [o for o in collection.all_objects if o.type == 'MESH']
    try:
        for obj in meshes:
            for part, indices in assign_pieces(obj, rig, not is_joint_mesh(obj)).items():
                indexed[part].append((obj, indices))
        missing = set(PARTS) - indexed.keys()
        if missing:
            raise ValueError(f'Source does not match the segmented Mixamo-bot adapter: {sorted(missing)}')
        originals = bpy.data.collections.new('Source meshes')
        collection.children.link(originals)
        originals.hide_viewport = originals.hide_render = True
        for obj in meshes:
            originals.objects.link(obj)
            collection.objects.unlink(obj)
        bot = Bot(source['character_id'], rig, collection, dict(indexed))
        get_component(bot, 'all')
        return Character(source['character_id'], None, rig, collection, bot.built)
    except Exception:
        objects = list(collection.all_objects)
        children = list(collection.children_recursive)
        for item in [collection, *children]:
            bpy.data.collections.remove(item)
        for obj in objects:
            if not obj.users_scene:
                bpy.data.objects.remove(obj, do_unlink=True)
        raise
