"""Load X-Bot once; reuse it when the animation script is rerun."""

import json
from pathlib import Path

import bpy


FOLDER = Path(__file__).resolve().parent


def load_xbot():
    """Return the saved asset's rig, appending its collection only if absent.

    This first loader uses the prepared asset as saved. Profile edits such as
    rest-bone changes are not applied by this asset-only loader.
    """
    for collection in bpy.context.scene.collection.children_recursive:
        if collection.get('loaded_character') == 'xbot':
            rigs = [o for o in collection.all_objects if o.type == 'ARMATURE']
            if len(rigs) != 1:
                raise ValueError('Loaded X-Bot must contain one rig')
            return rigs[0]

    profile = json.loads((FOLDER / 'profile.json').read_text())
    asset = profile['asset']
    with bpy.data.libraries.load(str(FOLDER / asset['file']), link=False) as (available, requested):
        if asset['collection'] not in available.collections:
            raise ValueError('X-Bot collection is missing from asset.blend')
        requested.collections = [asset['collection']]
    collection = requested.collections[0]
    rigs = [o for o in collection.all_objects if o.type == 'ARMATURE']
    if len(rigs) != 1:
        raise ValueError('X-Bot asset must contain one rig')
    bpy.context.scene.collection.children.link(collection)
    collection['loaded_character'] = 'xbot'
    return rigs[0]
