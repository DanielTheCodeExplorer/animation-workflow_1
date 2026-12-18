"""Explicitly save the connected Blender project, optionally to a new path."""

import argparse
from pathlib import Path

if __package__:
    from .connection import BlenderError, add_connection_options, execute, project_guard
else:
    from connection import BlenderError, add_connection_options, execute, project_guard


def save_project(destination=None, port=9876, timeout=30, blend=None, overwrite=False):
    root = Path(__file__).resolve().parents[1]
    target = str(Path(destination).expanduser().resolve()) if destination is not None else None
    if target is not None and Path(target).suffix.lower() != '.blend':
        raise ValueError('Save destination must end in .blend')
    code = project_guard(blend) + (
        f'_target = {target!r}\n'
        '_current = Path(bpy.data.filepath).resolve() if bpy.data.filepath else None\n'
        'if _target is None:\n'
        '    if _current is None:\n'
        '        raise RuntimeError("Unsaved project: provide a destination .blend path")\n'
        '    _target = str(_current)\n'
        '_destination = Path(_target)\n'
        f'if _destination.exists() and _destination != _current and not {overwrite!r}:\n'
        '    raise RuntimeError("Destination already exists; use --overwrite to replace it")\n'
        '_destination.parent.mkdir(parents=True, exist_ok=True)\n'
        '_result = bpy.ops.wm.save_as_mainfile(filepath=str(_destination), check_existing=False)\n'
        'if "FINISHED" not in _result:\n'
        '    raise RuntimeError("Blender did not finish saving the project")\n'
        f'_root = Path({str(root)!r})\n'
        'if _destination.is_relative_to(_root / "animation"):\n'
        '    _archive = _root / "archive" / "blender_backups" / _destination.parent.relative_to(_root / "animation")\n'
        '    for _backup in _destination.parent.glob("*.blend[0-9]*"):\n'
        '        if _backup.suffix[6:].isdigit() and _backup.is_file():\n'
        '            _archive.mkdir(parents=True, exist_ok=True)\n'
        '            _backup.replace(_archive / _backup.name)\n'
        'print("Saved:", bpy.data.filepath)\n'
    )
    return execute(code, port, timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', nargs='?', type=Path, help='Omit to save the current project in place')
    parser.add_argument('--overwrite', action='store_true', help='Allow replacing a different existing project')
    add_connection_options(parser)
    args = parser.parse_args()
    try:
        print(save_project(args.destination, args.port, args.timeout, args.blend, args.overwrite), end='')
    except (BlenderError, OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
