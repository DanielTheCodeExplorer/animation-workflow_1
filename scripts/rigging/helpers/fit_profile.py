"""Read and apply character-specific rest joints in armature-local space."""

import json
import math
from pathlib import Path

import bpy
from mathutils import Vector


def metadata_for(model):
    """Match the model filename even when its JSON has a different name."""
    matches = []
    model = model.resolve()
    root = Path(__file__).resolve().parents[3]
    candidates = list(model.parent.glob('*.json')) + list((root/'assets/characters').glob('*/character.json')) + list((root/'assets/parts').glob('*/part.json'))
    for path in dict.fromkeys(candidates):
        data = json.loads(path.read_text())
        if isinstance(data, dict) and data.get('model_file') and (path.parent/data['model_file']).resolve() == model:
            matches.append(path)
    if len(matches) > 1:
        raise ValueError(f'Multiple asset JSONs match {model.name}. Specify one explicitly.')
    return matches[0] if matches else None


def asset_path(path=None):
    if path:
        target = Path(path).expanduser()
        # The MCP runner sets Blender's working directory to scripts/rigging.
        if Path.cwd() == Path(__file__).resolve().parents[1] and not target.exists():
            target = Path(__file__).resolve().parents[3]/target
        return target.resolve(strict=True)
    if bpy.data.filepath:
        path = metadata_for(Path(bpy.data.filepath))
        if path:
            return path
    raise ValueError('Open a character .blend or specify --asset path/to/character.json')


def find_rig(data, name=None):
    expected = data.get('asset', {}).get('rig') or data.get('skeleton', {}).get('rig')
    name = name or expected
    rigs = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE'
            and (not name or o.name == name)]
    if len(rigs) != 1:
        raise ValueError(f'Expected one armature ({name or "any"}). Specify --rig with its name.')
    return rigs[0]


def select(rig, mesh=None):
    bpy.context.view_layer.update()
    if rig.name not in bpy.context.view_layer.objects or rig.hide_viewport or rig.hide_select:
        raise ValueError(f'Make {rig.name} visible and selectable first')
    rig.hide_set(False)
    bpy.ops.object.select_all(action='DESELECT')
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    if mesh:
        mesh.select_set(True)


def capture(rig):
    """Connected bones share their parent's tail, so each joint is editable once."""
    editing = rig.mode == 'EDIT'
    bones = rig.data.edit_bones if editing else rig.data.bones
    result = {}
    for bone in bones:
        if editing:
            head, tail, roll = bone.head, bone.tail, bone.roll
        else:
            head, tail = bone.head_local, bone.tail_local
            _, roll = bone.AxisRollFromMatrix(bone.matrix_local.to_3x3(), axis=tail-head)
        entry = {'parent': bone.parent.name if bone.parent else None,
                 'connected': bone.use_connect, 'deform': bone.use_deform}
        if not bone.use_connect:
            entry['head'] = [round(v, 8) for v in head]
        entry['tail'] = [round(v, 8) for v in tail]
        entry['roll'] = round(roll, 8)
        result[bone.name] = entry
    return {'space': 'armature_local', 'rig': rig.name, 'bones': result}


def validate_fit(rig, profile, scale=1.0):
    """Reject incompatible profiles before changing any rest positions."""
    if profile.get('space') != 'armature_local':
        raise ValueError('Expected skeleton.space = armature_local')
    bones = rig.data.edit_bones if rig.mode == 'EDIT' else rig.data.bones
    entries = profile['bones']
    if not entries or set(entries) != set(bones.keys()):
        raise ValueError(f'Bone names differ from {rig.name}. Check the character and skeleton.')
    joints = {}
    for bone in bones:
        entry = entries[bone.name]
        parent = bone.parent.name if bone.parent else None
        if (entry['parent'] != parent or entry['connected'] != bone.use_connect
                or entry['deform'] != bone.use_deform):
            raise ValueError(f'Incompatible hierarchy at {bone.name}')
        head = entries[parent]['tail'] if bone.use_connect else entry['head']
        tail, roll = entry['tail'], entry['roll']
        if (len(head) != 3 or len(tail) != 3 or
                not all(math.isfinite(v) for v in (*head, *tail, roll, scale)) or scale <= 0):
            raise ValueError(f'Invalid coordinates or roll for {bone.name}')
        # Older XBot/YBot files also store the connected head explicitly.
        if bone.use_connect and 'head' in entry and math.dist(head, entry['head']) > 1e-5:
            raise ValueError(f'{bone.name} must start at the tail of {parent}')
        start, end = Vector(head)*scale, Vector(tail)*scale
        if (end-start).length < 1e-6:
            raise ValueError(f'Zero-length bone {bone.name}')
        joints[bone.name] = start, end, roll
    return joints


def apply_fit(rig, profile, scale=1.0):
    if rig.data.users != 1 or not rig.data.is_editable:
        raise ValueError('Make the armature local and single-user before fine-tuning')
    joints = validate_fit(rig, profile, scale)
    select(rig)
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        for bone in rig.data.edit_bones:
            head, tail, roll = joints[bone.name]
            if not bone.use_connect:
                bone.head = head
            bone.tail = tail
            bone.roll = roll
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.update()
    print(f'{rig.name} — applied {len(joints)} rest bones')
