"""Extract original rigged body parts from the X-Bot and Y-Bot FBXs.

In Blender's Text Editor, edit BOT and COMPONENTS below and click Run Script.
From another Blender Python script, import load_bot and get_component.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import bmesh
import bpy


CHARACTER_ROOT = Path("/mnt/HDD/Animation Workflow/Blender/Characters")
BOT = "Y"
COMPONENTS = ("all",)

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


def source_path(name, root):
    folder = root / f"{name}-Bot"
    # Prefer the model's own filename if an actual X Bot is added later.
    for filename in (f"{name} Bot.fbx", f"{name}-Bot.fbx"):
        path = folder / filename
        if path.is_file():
            return path
    files = list(folder.glob("*.fbx"))
    if len(files) == 1:
        return files[0]
    raise FileNotFoundError(f"Expected a single FBX or a named {name} Bot in {folder}")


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


def load_bot(name, root=CHARACTER_ROOT):
    """Import the named bot with its bind rig and index its component geometry."""
    name = name.upper()
    if name not in ("X", "Y"):
        raise ValueError("Choose X or Y.")
    if bpy.context.mode != "OBJECT":
        raise RuntimeError("Switch to Object Mode before importing components.")

    path = source_path(name, Path(root))
    before = set(bpy.data.objects)
    try:
        result = bpy.ops.import_scene.fbx(filepath=str(path), use_anim=False)
        if "FINISHED" not in result:
            raise RuntimeError(f"FBX import failed: {path}")
        imported = set(bpy.data.objects) - before
        rigs = [obj for obj in imported if obj.type == "ARMATURE"]
        meshes = [obj for obj in imported if obj.type == "MESH"]
        if len(rigs) != 1 or not meshes:
            raise ValueError(f"Expected one armature and skinned meshes in {path}.")
        rig = rigs[0]
        bpy.context.view_layer.update()

        indexed = defaultdict(list)
        for obj in sorted(meshes, key=lambda item: item.name):
            if not any(mod.type == "ARMATURE" and mod.object == rig for mod in obj.modifiers):
                raise ValueError(f"{obj.name} is missing its armature modifier.")
            is_surface = not is_joint_mesh(obj)
            for part, indices in assign_pieces(obj, rig, is_surface).items():
                indexed[part].append((obj, indices))
        missing = set(PARTS) - indexed.keys()
        if missing:
            raise ValueError(f"{path.name} does not have the expected separate parts: {sorted(missing)}")
    except Exception:
        for obj in set(bpy.data.objects) - before:
            bpy.data.objects.remove(obj, do_unlink=True)
        raise

    collection = bpy.data.collections.new(f"{name} Bot Components")
    bpy.context.scene.collection.children.link(collection)
    source = bpy.data.collections.new("Source meshes")
    collection.children.link(source)
    source.hide_viewport = True
    source.hide_render = True

    rig.name = f"{name} Bot Rig"
    for obj in imported:
        target = collection if obj.type == "ARMATURE" else source
        target.objects.link(obj)
        for previous in list(obj.users_collection):
            if previous != target:
                previous.objects.unlink(obj)
    print(f"Loaded {name} from {path}")
    return Bot(name, rig, collection, dict(indexed))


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


def main():
    bot = load_bot(BOT)
    objects = {obj for name in COMPONENTS for obj in get_component(bot, name)}
    bpy.context.view_layer.update()
    for obj in list(bpy.context.selected_objects):
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    if objects:
        bpy.context.view_layer.objects.active = min(objects, key=lambda obj: obj.name)
    print(f"Created {len(objects)} editable meshes for {BOT}: {', '.join(COMPONENTS)}")


if __name__ == "__main__":
    main()
