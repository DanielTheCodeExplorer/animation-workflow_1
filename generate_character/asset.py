"""Package a generated GLB with metadata and a preview for Blender import."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def package(mesh, output, source, settings, overwrite=False, description=''):
    from .generate import save_mesh

    output = Path(output).resolve()
    if output.suffix.lower() != '.glb' or output.name == 'preview.png':
        raise ValueError('Choose a .glb file in its own asset folder')
    root = Path(__file__).resolve().parents[1]
    metadata = root/'assets/parts'/output.parent.name/'part.json'
    preview = metadata.parent/'part.png'
    parts = metadata.parent/'parts'
    is_component = True
    metadata.parent.mkdir(parents=True, exist_ok=True)
    targets = (output, metadata, preview)
    if not overwrite and any(path.exists() for path in targets):
        raise FileExistsError('Asset files exist. Choose a new asset folder or use --overwrite.')
    if parts.exists() and not parts.is_dir():
        raise ValueError('The parts path must be a folder')
    blender = shutil.which('blender') or '/opt/blender/blender'
    if not Path(blender).is_file():
        raise FileNotFoundError('Blender is required to create the asset preview.')
    source = Path(source).resolve(strict=True)
    metadata_content = {
        'schema_version': 1,
        'asset_id': output.parent.name,
        'name': output.stem.replace('-', ' ').replace('_', ' ').title(),
        'description': description or 'Image-generated 3D mesh. Inspect the preview before use.',
        'model_file': str(output),
        'preview_file': preview.name,
        'parts_directory': 'parts',
        'format': 'glTF 2.0 binary', 'type': 'part',
        'tags': ['hunyuan3d', 'generated', 'unrigged', 'untextured'],
        'generation': {
            'model': 'Hunyuan3D-2.1',
            'reference_image': str(source),
            'reference_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
            **settings,
        },
        'geometry': {
            'vertices': len(mesh.vertices),
            'triangles': len(mesh.faces[mesh.area_faces > 0]),
            'watertight': bool(mesh.is_watertight),
            'extents_gltf_xyz': mesh.extents.tolist(),
            'coordinate_system': 'glTF Y-up, converted to Z-up by the Blender importer',
            'scale': 'Normalized model. Set the intended physical size when importing.',
        },
        'rig': {'has_skeleton': False, 'has_animations': False},
        'materials': {'textured': False},
        'preview': {'type': 'neutral clay render', 'changes_model_materials': False},
        'limitations': ['Generated face, fingers and hidden surfaces may need modeling corrections.'],
        'license': 'Not recorded. Check the source image rights and Hunyuan license for intended use.',
    }
    if is_component:
        metadata_content.pop('parts_directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent.parent) as temporary:
        stage = Path(temporary)
        save_mesh(mesh, stage/output.name, False)
        result = subprocess.run(
            [blender, '-b', '--factory-startup', '-t', '8', '--python-exit-code', '1',
             '-P', str(Path(__file__).with_name('preview.py')), '--',
             str(stage/output.name), str(stage/preview.name)],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode or not (stage/preview.name).is_file():
            raise RuntimeError('Asset preview failed. '+result.stdout[-1500:]+result.stderr[-1500:])
        (stage/metadata.name).write_text(json.dumps(metadata_content, indent=2)+'\n')
        if not is_component:
            parts.mkdir(exist_ok=True)
        for target in targets:
            if overwrite:
                shutil.copy2(stage/target.name, target)
            else:
                with target.open('xb') as output_file, (stage/target.name).open('rb') as input_file:
                    shutil.copyfileobj(input_file, output_file)
    print('Asset ready', output.parent)
