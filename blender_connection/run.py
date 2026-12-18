"""Run a Python file in the existing Blender session without resetting it."""

import argparse
from pathlib import Path
import sys

if __package__:
    from .connection import BlenderError, add_connection_options, execute, project_guard
else:
    from connection import BlenderError, add_connection_options, execute, project_guard


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run_file(script, port=9876, timeout=30, blend=None, script_args=None):
    path = Path(script).expanduser().resolve()
    if path.suffix not in ('.py', '.bpy') or not path.is_file():
        raise ValueError(f'Expected an existing .py or .bpy script: {path}')
    source = path.read_bytes()
    compile(source, str(path), 'exec')  # Catch syntax errors before sending anything.
    # A separate namespace avoids leaking runner variables into user code.
    # Restore process-wide settings even if the script fails.
    wrapper = (
        'import os, sys\n'
        '_old_path, _old_argv, _old_cwd = sys.path[:], sys.argv[:], os.getcwd()\n'
        'try:\n'
        f'    sys.path.insert(0, {str(PROJECT_ROOT)!r})\n'
        f'    sys.path.insert(0, {str(path.parent)!r})\n'
        f'    sys.argv = {[str(path), *(script_args or [])]!r}\n'
        f'    os.chdir({str(path.parent)!r})\n'
        f'    exec(compile({source!r}, {str(path)!r}, "exec"), '
        f'{{"__name__": "__main__", "__file__": {str(path)!r}, "__package__": None}})\n'
        'except SystemExit as _exit:\n'
        '    if _exit.code not in (None, 0):\n'
        '        raise RuntimeError(f"Script exited with status {_exit.code}") from _exit\n'
        'finally:\n'
        '    sys.path[:] = _old_path\n'
        '    sys.argv = _old_argv\n'
        '    os.chdir(_old_cwd)\n'
        '    for screen in bpy.data.screens:\n'
        '        for area in screen.areas:\n'
        '            area.tag_redraw()\n'
    )
    return execute(project_guard(blend) + wrapper, port, timeout)


def main():
    arguments = sys.argv[1:]
    script_args = []
    if '--' in arguments:
        index = arguments.index('--')
        arguments, script_args = arguments[:index], arguments[index + 1:]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('script', type=Path)
    add_connection_options(parser)
    args = parser.parse_args(arguments)
    try:
        print(run_file(args.script, args.port, args.timeout, args.blend, script_args), end='')
        print(f'Executed {args.script.name} in Blender. Project not automatically saved.')
    except (BlenderError, OSError, ValueError, SyntaxError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
