"""Link one character collection and make its rig available for local animation."""

import json
from pathlib import Path

import bpy


def load_character(profile, location=(0, 0, 0)):
    profile = Path(profile).resolve()
    data = json.loads(profile.read_text())
    model = (profile.parent / data['model_file']).resolve(strict=True)
    if model == Path(bpy.data.filepath).resolve():
        raise ValueError('Open an animation scene to link this character')
    name = data['asset']['collection']
    scene = bpy.context.scene

    def overrides():
        for collection in scene.collection.children_recursive:
            override = collection.override_library
            if override and override.reference.name == name:
                path = bpy.path.abspath(override.reference.library.filepath)
                if Path(path).resolve() == model:
                    yield collection

    def armature(collection):
        rigs = [o for o in collection.all_objects if o.type == 'ARMATURE']
        if len(rigs) != 1:
            raise ValueError(f'Expected one rig in {collection.name}')
        return rigs[0]

    existing = list(overrides())
    if len(existing) > 1:
        raise ValueError(f'Multiple instances of {name} in this scene')
    if existing:
        # Reload the geometry in place. The local rig keeps its pose and actions.
        if bpy.context.mode != 'OBJECT':
            raise ValueError('Switch to Object Mode before refreshing a character')
        existing[0].override_library.reference.library.reload()
        bpy.context.view_layer.update()
        return armature(next(overrides()))

    with bpy.data.libraries.load(str(model), link=True) as (source, target):
        if name not in source.collections:
            raise ValueError(f'{name} missing from {model}')
        target.collections = [name]
    linked = target.collections[0]
    armature(linked)
    scene.collection.children.link(linked)
    try:
        bpy.context.view_layer.update()
        local = linked.override_hierarchy_create(scene, bpy.context.view_layer,
                                                 do_fully_editable=True)
    finally:
        if linked in list(scene.collection.children):
            scene.collection.children.unlink(linked)
    rig = armature(local)
    rig.location = location
    bpy.context.view_layer.update()
    return rig
