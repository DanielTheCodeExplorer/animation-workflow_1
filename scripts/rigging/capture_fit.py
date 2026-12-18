"""Save a rest skeleton to the character's existing JSON. Never save the .blend."""

import argparse
import json
from pathlib import Path
import sys
import tempfile

import bpy

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.rigging.helpers.fit_profile import asset_path, capture, find_rig, validate_fit


def save_fit(path, data, rig, height=None):
    profile = capture(rig)
    validate_fit(rig, profile)
    if height is not None:
        profile['height_m'] = height
    data['skeleton'] = profile
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        stage = Path(folder)/path.name
        stage.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+'\n')
        stage.chmod(path.stat().st_mode)
        stage.replace(path)
    print(f'Saved {len(profile["bones"])} bones to {path}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--asset', help='Asset JSON. Defaults to the open character file.')
    parser.add_argument('--rig', help='Armature in the open scene')
    parser.add_argument('--replace', action='store_true', help='Replace an existing fit')
    parser.add_argument('--height', type=float, help='Target height in metres for an unrigged GLB')
    parser.add_argument('--skeleton', default='standing', help='standing or a custom layout JSON')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv
                             else sys.argv[1:] if sys.argv[0].endswith('.py') else [])
    path = asset_path(args.asset)
    data = json.loads(path.read_text())
    if 'skeleton' in data and not args.replace:
        parser.error('This asset already has a skeleton. Use --replace to update it.')
    model = path.parent/data['model_file']
    if model.suffix.lower() == '.glb':
        if not bpy.app.background or args.rig or not args.height:
            parser.error('Measure GLBs in background Blender with --height in metres.')
        from scripts.rigging.fit_character import measure
        layout = args.skeleton if args.skeleton == 'standing' else str(Path(args.skeleton).resolve())
        spec = {'name': model.stem, 'mesh': model.name, 'height': args.height, 'skeleton': layout}
        _, rig, _ = measure(spec, path.parent)
    else:
        if args.height is not None or args.skeleton != 'standing':
            parser.error('Height and layout options are for GLBs only.')
        if not args.rig and (not bpy.data.filepath or Path(bpy.data.filepath).resolve() != model.resolve()):
            parser.error('Open the asset .blend or explicitly choose --rig in a scene.')
        rig = find_rig(data, args.rig)
    save_fit(path, data, rig, args.height)


if __name__ == '__main__':
    main()
