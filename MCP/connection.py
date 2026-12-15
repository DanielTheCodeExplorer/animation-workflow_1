"""Communication with the Blender MCP add-on's local socket server.

This is a client for the add-on, not a replacement MCP server. It never starts
Blender, opens a project, clears a scene, or saves anything on its own.
"""

import argparse
import json
from pathlib import Path
import socket
import time
import math


class BlenderError(RuntimeError):
    """A connection, protocol, or Blender execution error."""


def request(command, port=9876, timeout=30):
    """Send one JSON request and receive one complete JSON response."""
    if not 1 <= port <= 65535:
        raise ValueError('Port must be between 1 and 65535')
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('Timeout must be positive and finite')
    deadline = time.monotonic() + timeout
    sent = False
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=min(timeout, 2)) as client:
            sent = True  # A failed send can still deliver part or all of a request.
            client.sendall(json.dumps(command).encode('utf-8'))
            buffer = bytearray()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('Response deadline reached')
                client.settimeout(remaining)
                chunk = client.recv(8192)
                if not chunk:
                    raise BlenderError('Blender disconnected before confirming the request. '
                                       'Check the scene before retrying; changes may have occurred.')
                buffer.extend(chunk)
                if len(buffer) > 16 * 1024 * 1024:
                    raise BlenderError('Blender response exceeded 16 MB')
                try:
                    response = json.loads(buffer)
                    break
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
    except ConnectionRefusedError as error:
        raise BlenderError(f'No Blender add-on is listening on port {port}. '
                           'Open Blender and start its MCP connection. No window was launched.') from error
    except OSError as error:
        uncertainty = ' Check Blender before retrying; the request may have executed.' if sent else ''
        raise BlenderError(f'Blender connection failed: {error}.{uncertainty}') from error
    if not isinstance(response, dict) or response.get('status') not in ('success', 'error'):
        raise BlenderError('Unexpected response from the Blender add-on')
    if response['status'] == 'error':
        message = response.get('message', 'Request failed')
        try:
            details = json.loads(message)
            if isinstance(details, dict):
                message = details.get('traceback') or details.get('message') or message
        except (ValueError, TypeError):
            pass
        raise BlenderError(f'Blender execution failed: {message}')
    return response.get('result')


def execute(code, port=9876, timeout=30):
    """Run Python in Blender and return captured printed output."""
    result = request({'type': 'execute_code', 'params': {'code': code}}, port, timeout)
    if not isinstance(result, dict) or not isinstance(result.get('result'), str):
        raise BlenderError('Expected captured Python output from the Blender add-on')
    return result['result']


def project_guard(blend=None):
    """Code to check the intended project in the same request as an operation."""
    code = 'import bpy\nfrom pathlib import Path\n'
    if blend is not None:
        expected = str(Path(blend).expanduser().resolve())
        code += (
            f'if not bpy.data.filepath or Path(bpy.data.filepath).resolve() != Path({expected!r}):\n'
            f'    raise RuntimeError("Wrong Blender project. Expected: " + {expected!r} '
            '+ "; open: " + (bpy.data.filepath or "<unsaved>"))\n'
        )
    return code


def add_connection_options(parser):
    parser.add_argument('--port', type=int, default=9876, help='Local add-on port (default: 9876)')
    parser.add_argument('--timeout', type=float, default=30, help='Response timeout in seconds (default: 30)')
    parser.add_argument('--blend', type=Path, help='Require this project to already be open; never opens it')


def main():
    parser = argparse.ArgumentParser(description='Check the connected Blender without changing it.')
    add_connection_options(parser)
    parser.add_argument('--addons', action='store_true', help='Also list enabled Blender add-ons/extensions')
    args = parser.parse_args()
    code = project_guard(args.blend) + (
        'print("Blender:", bpy.app.version_string)\n'
        'print("Project:", bpy.data.filepath or "<unsaved>")\n'
        'print("Scene:", bpy.context.scene.name)\n'
        'print("Frame:", bpy.context.scene.frame_current)\n'
    )
    if args.addons:
        code += (
            'print("Enabled add-ons/extensions:")\n'
            'for name in sorted(bpy.context.preferences.addons.keys()):\n'
            '    print("  " + name)\n'
        )
    try:
        print(execute(code, args.port, args.timeout), end='')
    except (BlenderError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
