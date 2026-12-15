"""Character data contracts, independent of Blender and source-model naming.

Each characters/<id>/ bundle contains profile.json, asset.blend and an optional
source.json for rebuilding. A profile describes one rig with any number/names of
bones and body regions. Role mappings are optional character data.
"""

import json
import math
import os
from pathlib import Path
import re
import tempfile

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CHARACTER_LIBRARY = PROJECT_ROOT / 'characters'
SCHEMA_VERSION = 2
ROTATION_MODES = {'XYZ', 'XZY', 'YXZ', 'YZX', 'ZXY', 'ZYX', 'QUATERNION', 'AXIS_ANGLE'}


def validate_id(character_id):
    if not isinstance(character_id, str) or not re.fullmatch(r'[a-z][a-z0-9_-]*', character_id):
        raise ValueError('character_id must be a lowercase identifier, e.g. hero_01')
    return character_id


def default_profile(character_id, library=CHARACTER_LIBRARY):
    return Path(library) / validate_id(character_id) / 'profile.json'


def list_profiles(library=CHARACTER_LIBRARY):
    return sorted(Path(library).glob('*/profile.json'))


def vector(values, count, label):
    """Validate a numeric list; label identifies the JSON field in error messages."""
    if not isinstance(values, (list, tuple)) or len(values) != count:
        raise ValueError(f'{label} must contain {count} numbers')
    # Python treats booleans as integers, but true/false are not valid coordinates.
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
        raise ValueError(f'{label} must contain finite numbers')
    return values

def validate_transform(value, label):
    """Check position/scale and the rotation format selected by rotation_mode."""
    vector(value['location'], 3, f'{label}.location')
    vector(value['scale'], 3, f'{label}.scale')
    mode = value['rotation_mode']
    if mode not in ROTATION_MODES:
        raise ValueError(f'{label}: unsupported rotation mode {mode}')
    # Euler angles use three values; quaternion and axis-angle use four.
    vector(value['rotation'], 4 if mode in ('QUATERNION', 'AXIS_ANGLE') else 3, f'{label}.rotation')

def validate_profile(profile):
    """Check the profile's structure and values without requiring Blender."""
    try:
        if profile['schema_version'] != SCHEMA_VERSION:
            raise ValueError('Unsupported character profile schema_version')
        validate_id(profile['character_id'])
        if not isinstance(profile['display_name'], str) or not profile['display_name'].strip():
            raise ValueError('display_name must be a nonempty string')
        asset = profile['asset']
        if not isinstance(asset['file'], str) or not asset['file'].endswith('.blend'):
            raise ValueError('asset.file must reference a .blend file')
        if not isinstance(asset['collection'], str):
            raise ValueError('asset.collection must be a collection name')
        for label, height in [('height', profile['height']), ('asset.base_height', asset['base_height'])]:
            if isinstance(height, bool) or not isinstance(height, (int, float)) or not math.isfinite(height) or height <= 0:
                raise ValueError(f'{label} must be positive and finite')
        vector(asset['root_scale'], 3, 'asset.root_scale')
        if any(abs(v) < 1e-12 for v in asset['root_scale']):
            raise ValueError('asset.root_scale cannot contain zero')
        validate_transform(profile['object'], 'object')
        validate_transform(profile['rig_transform'], 'rig_transform')
        bones = profile['skeleton']['bones']
        if profile['skeleton']['space'] != 'armature_local' or not isinstance(bones, dict) or not bones:
            raise ValueError('skeleton must contain armature_local bone definitions')
        for name, bone in bones.items():
            vector(bone['head'], 3, f'{name}.head')
            vector(bone['tail'], 3, f'{name}.tail')
            if sum((a-b)**2 for a,b in zip(bone['head'], bone['tail'])) < 1e-12:
                raise ValueError(f'{name} has zero length')
            vector([bone['roll']], 1, f'{name}.roll')
            # Walk the parent chain to reject missing parents and circular links.
            # apply_skeleton relies on this check when rebuilding the hierarchy.
            ancestors = {name}
            parent = bone['parent']
            while parent is not None:
                if parent not in bones:
                    raise ValueError(f'{name} references missing parent {parent}')
                if parent in ancestors:
                    raise ValueError(f'Bone parenting cycle involving {name}')
                ancestors.add(parent)
                parent = bones[parent]['parent']
        for name, transform in profile['pose'].items():
            if name not in bones:
                raise ValueError(f'Pose references missing bone {name}')
            validate_transform(transform, f'pose.{name}')
        if not isinstance(profile['components'], dict):
            raise ValueError('components must be a dictionary')
        for role, targets in profile.get('roles', {}).items():
            for target in [targets] if isinstance(targets, str) else targets:
                if target not in bones:
                    raise ValueError(f'Role {role} references missing bone {target}')
        for name, component in profile['components'].items():
            if not isinstance(component['objects'], list) or not component['objects'] or not all(isinstance(v, str) and v for v in component['objects']):
                raise ValueError(f'components.{name}.objects must list stable asset object identifiers')
            if not isinstance(component['visible'], bool):
                raise ValueError(f'components.{name}.visible must be true or false')
    except (KeyError, TypeError) as error:
        raise ValueError(f'Incomplete or invalid character profile: {error}') from error
    return profile

def read_profile(path):
    """Read UTF-8 JSON and return it only after schema/value validation."""
    return validate_profile(json.loads(Path(path).read_text(encoding='utf-8')))

def write_profile(path, profile):
    """Save readable JSON by atomically replacing the destination file."""
    validate_profile(profile)
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    source = json.dumps(profile, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    temporary = None
    try:
        # Finish writing a temporary file first, so a watcher cannot read a
        # half-written profile. The same directory keeps the rename atomic.
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix=f'.{path.stem}-', suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(source)
        temporary.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
