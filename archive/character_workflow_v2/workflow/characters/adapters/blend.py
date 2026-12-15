"""Import an existing Blender collection without assuming its rig convention."""

from ..scene import Character


def import_source(source):
    import bpy
    with bpy.data.libraries.load(source['file'], link=False) as (available, requested):
        if source['collection'] not in available.collections:
            raise ValueError('Source collection is missing')
        requested.collections = [source['collection']]
        # Request named references explicitly so Blender's collision suffixes
        # cannot break mappings when similarly named characters already exist.
        references = set(name for names in source.get('components', {}).values() for name in names)
        if source.get('rig'):
            references.add(source['rig'])
        if not references.issubset(available.objects):
            raise ValueError('A source rig/component object is missing from the library')
        reference_names = sorted(references)
        requested.objects = list(reference_names)
    collection = requested.collections[0]
    references = dict(zip(reference_names, requested.objects))
    try:
        bpy.context.scene.collection.children.link(collection)
        rigs = [o for o in collection.all_objects if o.type == 'ARMATURE' and
                (not source.get('rig') or o == references[source['rig']])]
        meshes = {o.name: o for o in collection.all_objects if o.type == 'MESH'}
        if len(rigs) != 1 or not meshes:
            raise ValueError('Specify one primary rig and include body geometry')
        if source.get('components'):
            parts = {key: tuple(references[name] for name in names) for key,names in source['components'].items()}
            if any(o not in collection.all_objects[:] or o.type != 'MESH' for group in parts.values() for o in group):
                raise ValueError('Mapped components must be meshes inside the chosen source collection')
        else:
            parts = {name: (obj,) for name,obj in meshes.items() if not obj.hide_render}
        bpy.context.view_layer.update()
        return Character(source['character_id'], None, rigs[0], collection, parts)
    except Exception:
        objects = list(collection.all_objects)
        children = list(collection.children_recursive)
        for item in [collection, *children]:
            bpy.data.collections.remove(item)
        for obj in objects:
            if not obj.users_scene:
                bpy.data.objects.remove(obj, do_unlink=True)
        raise
