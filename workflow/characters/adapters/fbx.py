"""Import any single-primary-rig FBX; no bone names or anatomy are assumed."""

from ..scene import Character


def resolve_name(objects, requested):
    """Resolve source names even when Blender appends a numeric collision suffix."""
    exact = [obj for obj in objects if obj.name == requested]
    matches = exact or [obj for obj in objects if obj.name.rpartition('.')[0] == requested
                        and obj.name.rpartition('.')[2].isdigit()]
    if len(matches) != 1:
        raise ValueError(f'Source object {requested!r} is missing or ambiguous')
    return matches[0]


def import_source(source):
    import bpy
    before = set(bpy.data.objects)
    collection = bpy.data.collections.new(source['display_name'])
    bpy.context.scene.collection.children.link(collection)
    try:
        result = bpy.ops.import_scene.fbx(filepath=source['file'], use_anim=False)
        if 'FINISHED' not in result:
            raise ValueError('FBX import did not finish')
        imported = set(bpy.data.objects) - before
        rigs = [o for o in imported if o.type == 'ARMATURE']
        if source.get('rig'):
            rigs = [resolve_name(rigs, source['rig'])]
        meshes = [o for o in imported if o.type == 'MESH']
        if len(rigs) != 1 or not meshes:
            raise ValueError('Source needs a primary armature and body meshes; specify rig if ambiguous')
        for obj in imported:
            collection.objects.link(obj)
            for old in list(obj.users_collection):
                if old != collection:
                    old.objects.unlink(obj)
        if source.get('components'):
            parts = {key: tuple(resolve_name(meshes, name) for name in names)
                     for key,names in source['components'].items()}
            assigned = {obj for group in parts.values() for obj in group}
            if assigned != set(meshes):
                raise ValueError('Source component mapping must include every body mesh')
        else:
            parts = {obj.name: (obj,) for obj in meshes}
        bpy.context.view_layer.update()
        return Character(source['character_id'], None, rigs[0], collection, parts)
    except Exception:
        for obj in set(bpy.data.objects) - before:
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)
        raise
