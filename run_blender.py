"""Open or reuse Blender to run any Python script; optionally rerun on save."""

import argparse
import ast
import copy
import hashlib
import importlib
import importlib.abc
import importlib.machinery
import json
import math
import os
import pprint
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

RUNNER = Path(__file__).resolve()
IGNORED_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", "archive", "outputs"}


class RunnerError(Exception):
    """A connection, configuration, or script execution failure."""


class ScriptError(RunnerError):
    """Blender received the request, but the script failed."""


def request(command, port=9876, timeout=30):
    """Return None only when no local MCP server is listening."""
    try:
        connection = socket.create_connection(("127.0.0.1", port), timeout=2)
    except ConnectionRefusedError:
        return None
    with connection:
        connection.settimeout(timeout)
        connection.sendall(json.dumps(command).encode())
        buffer = bytearray()
        while True:
            chunk = connection.recv(8192)
            if not chunk:
                raise RunnerError("Blender disconnected before confirming the request.")
            buffer.extend(chunk)
            try:
                response = json.loads(buffer)
                break
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
    if not isinstance(response, dict):
        raise RunnerError("Unexpected response from the Blender MCP port.")
    if response.get("status") != "success":
        message = response.get("message", "Blender could not run the request.")
        try:
            details = json.loads(message)
            message = details.get("traceback") or details.get("message") or message
        except (ValueError, TypeError, AttributeError):
            pass
        raise ScriptError(str(message))
    return response


def update_open_blender(payload, blend=None, port=9876, timeout=30):
    code = "import runpy\n"
    if blend:
        code += (
            "from pathlib import Path\n"
            f"if Path(bpy.data.filepath).resolve() != Path({str(blend)!r}):\n"
            "    raise RuntimeError('Open the requested blend file in Blender first.')\n"
        )
    code += (
        f"runner = runpy.run_path({str(RUNNER)!r})\n"
        f"runner['run_script'](**{payload!r})\n"
    )
    response = request({"type": "execute_code", "params": {"code": code}}, port, timeout)
    if response is None:
        return False
    output = response.get("result", {}).get("result", "")
    if output:
        print(output, end="" if output.endswith("\n") else "\n", flush=True)
    print(f"Updated {Path(payload['script']).name} in Blender.", flush=True)
    return True


def find_blender(explicit=None):
    executable = explicit or os.environ.get("BLENDER_PATH") or shutil.which("blender")
    if executable:
        return executable
    candidates = [Path("/opt/blender/blender"), Path("/snap/bin/blender"),
                  Path("/Applications/Blender.app/Contents/MacOS/Blender")]
    program_files = os.environ.get("ProgramFiles")
    if program_files:
        candidates.extend(sorted((Path(program_files) / "Blender Foundation").glob("Blender */blender.exe"), reverse=True))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    raise RunnerError('Blender was not found. Use --blender "/path/to/blender" or set BLENDER_PATH.')


def launch_blender(payload, executable=None, blend=None):
    command = [find_blender(executable)]
    if blend:
        command.append(str(blend))
    command.extend(["--python", str(RUNNER), "--", "--runner-payload", json.dumps(payload)])
    process = subprocess.Popen(command)
    print("Opened Blender and sent the script to its startup runner.", flush=True)
    return process


def wait_for_server(process, port, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RunnerError("Blender exited before its MCP server became ready.")
        response = request({"type": "ping"}, port, timeout=2)
        if response is not None:
            return
        time.sleep(0.25)
    raise RunnerError("Blender MCP did not become ready. Enable/start the addon in Blender, then rerun the command.")


def snapshot(root):
    """Hash source files so quick, same-size edits are detected too."""
    result = {}
    for directory, folders, filenames in os.walk(root):
        folders[:] = [name for name in folders if name not in IGNORED_DIRS and not name.startswith(".")]
        for name in filenames:
            if name.endswith((".py", ".json")):
                path = Path(directory) / name
                try:
                    result[str(path)] = hashlib.sha256(path.read_bytes()).digest()
                except FileNotFoundError:
                    pass  # An editor may briefly replace a file during save.
    return result


def watch(payload, baseline, port, timeout, interval):
    root = Path(payload["project_root"])
    print(f"Watching Python and JSON files in {root}. Save to update; Ctrl+C stops watching and leaves Blender open.", flush=True)
    pending = baseline
    changed_at = time.monotonic()
    while True:
        time.sleep(interval)
        current = snapshot(root)
        if current != pending:
            pending = current
            changed_at = time.monotonic()
        elif current != baseline and time.monotonic() - changed_at >= 0.3:
            rebuild = needs_rebuild(baseline, current)
            baseline = current
            if not rebuild:
                continue
            try:
                if not update_open_blender(payload, port=port, timeout=timeout):
                    raise RunnerError("Blender MCP stopped. Start it and rerun this command.")
            except ScriptError as error:
                print(f"Script failed: {error}\nFix the code and save to retry.", file=sys.stderr, flush=True)


def positive_float(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be a positive finite number")
    return value


def main():
    # Arguments after -- belong to the user's script, including its own flags.
    arguments = sys.argv[1:]
    script_args = []
    if "--" in arguments:
        separator = arguments.index("--")
        script_args = arguments[separator + 1:]
        arguments = arguments[:separator]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="Python script or character JSON profile to run")
    parser.add_argument("--script", type=Path, help="Alternative to the positional script path")
    parser.add_argument("--blender", help="Blender executable (or set BLENDER_PATH)")
    parser.add_argument("--blend", type=Path, help="Optional .blend file; open it first if Blender is already running")
    parser.add_argument("--keep-scene", action="store_true", help="Preserve the scene instead of rebuilding camera and light")
    parser.add_argument("--project-root", type=Path, help="Import, working and watch directory; defaults to this project for project files")
    parser.add_argument("--watch", action="store_true", help="Rerun when Python or JSON files under the project root change")
    parser.add_argument("--no-sync", action="store_true", help="Disable Blender-to-settings writes for this run")
    parser.add_argument("--port", type=int, default=9876, help="Local Blender MCP port (default: 9876)")
    parser.add_argument("--timeout", type=positive_float, default=30, help="Seconds to wait for an execution response")
    parser.add_argument("--startup-timeout", type=positive_float, default=30, help="Seconds to wait for MCP in watch mode")
    parser.add_argument("--interval", type=positive_float, default=0.5, help="Watch polling interval in seconds")
    args = parser.parse_args(arguments)
    if bool(args.file) == bool(args.script):
        parser.error("choose a file: python3 run_blender.py characters/xbot/profile.json (or use --script)")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    script = (args.file or args.script).expanduser().resolve()
    if not script.is_file() or script.suffix not in (".py", ".json"):
        parser.error(f"Expected an existing Python script or JSON character profile: {script}")
    default_root = RUNNER.parent if script.is_relative_to(RUNNER.parent) else script.parent
    root = (args.project_root or default_root).expanduser().resolve()
    if not root.is_dir() or not script.is_relative_to(root):
        parser.error("--project-root must be a directory containing the script")
    blend = args.blend.expanduser().resolve() if args.blend else None
    if blend and not blend.is_file():
        parser.error(f"Blend file does not exist: {blend}")
    payload = dict(script=str(script), project_root=str(root), keep_scene=args.keep_scene,
                   script_args=script_args, sync=not args.no_sync)
    try:
        # Catch main-script syntax errors before opening or changing Blender.
        if script.suffix == ".json":
            from workflow.characters.profiles import read_profile
            read_profile(script)
        else:
            compile(script.read_bytes(), str(script), "exec")
        baseline = snapshot(root) if args.watch else None
        if not update_open_blender(payload, blend, args.port, args.timeout):
            process = launch_blender(payload, args.blender, blend)
            if args.watch:
                wait_for_server(process, args.port, args.startup_timeout)
        if args.watch:
            watch(payload, baseline, args.port, args.timeout, args.interval)
    except KeyboardInterrupt:
        print("\nStopped watching; Blender remains open.")
    except (OSError, RunnerError, SyntaxError, ValueError) as error:
        parser.exit(1, f"Blender runner: {error}\n")


def reset_scene():
    """Replace the active scene with a camera and light, ready for user objects."""
    import bpy

    previous = bpy.context.scene
    objects = list(previous.objects)
    collections = list(previous.collection.children_recursive)
    world = previous.world

    # Names in bpy.data.objects are global, including across scenes.
    for name in ("Camera", "Light"):
        existing = bpy.data.objects.get(name)
        if existing and (existing not in objects or len(existing.users_scene) > 1):
            raise RuntimeError(
                f"{name!r} belongs to another scene. Use --keep-scene or a separate Blender file."
            )

    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Before script scene rebuild")

    fresh = bpy.data.scenes.new("Script Scene")
    for window in bpy.context.window_manager.windows:
        if window.scene == previous:
            window.scene = fresh
    bpy.data.scenes.remove(previous)
    for collection in collections:
        if collection.users == 0:
            bpy.data.collections.remove(collection)
    for obj in objects:
        if not obj.users_scene:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                bpy.data.batch_remove(ids=[data])
    if world and world.users == 0:
        bpy.data.worlds.remove(world)

    fresh.world = bpy.data.worlds.new("World")
    fresh.world.use_nodes = True
    background = next(n for n in fresh.world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.05, 0.05, 0.05, 1)

    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    fresh.collection.objects.link(camera)
    camera.location = (7.3589, -6.9258, 4.9583)
    camera.rotation_euler = tuple(math.radians(a) for a in (63.559, 0, 46.692))
    fresh.camera = camera
    light = bpy.data.objects.new("Light", bpy.data.lights.new("Light", "POINT"))
    fresh.collection.objects.link(light)
    light.location = (4.0762, 1.0055, 5.9039)
    light.data.energy = 1000



def is_project_file(filename, root):
    if not filename or not isinstance(filename, (str, os.PathLike)):
        return False
    path = Path(filename).resolve()
    return path.is_relative_to(root) and not any(part in IGNORED_DIRS for part in path.relative_to(root).parts)


class FreshSourceLoader(importlib.machinery.SourceFileLoader):
    """Read local source on each import, bypassing timestamp-based .pyc caches."""

    def get_code(self, fullname):
        return self.source_to_code(self.get_data(self.path), self.path)


class ProjectImports(importlib.abc.MetaPathFinder):
    def __init__(self, root):
        self.root = root

    def find_spec(self, fullname, path=None, target=None):
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec and isinstance(spec.loader, importlib.machinery.SourceFileLoader) and is_project_file(spec.origin, self.root):
            spec.loader = FreshSourceLoader(fullname, spec.origin)
            return spec
        return None


def run_script(script, keep_scene=False, project_root=None, script_args=None, sync=True):
    """Blender-side entry point shared by startup and MCP execution."""
    import bpy

    script = Path(script).resolve()
    root = Path(project_root).resolve() if project_root else script.parent
    if script.suffix == ".json":
        from workflow.characters.profiles import read_profile
        profile = read_profile(script)
        compiled = None
    else:
        compiled = compile(script.read_bytes(), str(script), "exec")
    stop_scene_sync(flush=sync)
    if not keep_scene:
        reset_scene()

    importlib.invalidate_caches()
    for name, module in list(sys.modules.items()):
        if name != "__main__" and (
            getattr(module, "__blender_runner_local__", False)
            or is_project_file(getattr(module, "__file__", None), root)
        ):
            del sys.modules[name]
    previous_path, previous_argv = sys.path[:], sys.argv[:]
    previous_cwd, previous_finders = Path.cwd(), sys.meta_path[:]
    sys.path[:0] = [str(script.parent), str(root)]
    sys.argv = [str(script), *(script_args or [])]
    sys.meta_path.insert(0, ProjectImports(root))
    try:
        os.chdir(root)
        namespace = {"__name__": "__main__", "__file__": str(script), "__package__": None, "__spec__": None}
        try:
            if compiled is None:
                from workflow.characters.loading import run_profile_cli
                run_profile_cli(script, script_file=script)
            else:
                exec(compiled, namespace)
        except SystemExit as error:
            if error.code not in (None, 0):
                raise RuntimeError(f"Script exited with status {error.code}") from error
    finally:
        for name, module in list(sys.modules.items()):
            if name != "__main__" and is_project_file(getattr(module, "__file__", None), root):
                module.__blender_runner_local__ = True
        sys.path[:] = previous_path
        sys.argv = previous_argv
        sys.meta_path[:] = previous_finders
        os.chdir(previous_cwd)
        for screen in bpy.data.screens:
            for area in screen.areas:
                area.tag_redraw()
    if sync:
        start_scene_sync(root)
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Script scene rebuilt")

# A content checksum marks Blender-originated settings writes. The watcher can
# acknowledge those writes without rebuilding the scene the user is editing.
SYNC_MARKER = b"# blender-sync-sha256: "
SYNC_STATE_KEY = "animation_workflow_scene_sync"


def source_digest(source):
    return hashlib.sha256(source).hexdigest()


def blender_saved_digest(path):
    try:
        source = Path(path).read_bytes()
    except OSError:
        return None
    header, separator, body = source.partition(b"\n")
    if separator and header.startswith(SYNC_MARKER):
        if header[len(SYNC_MARKER):].decode("ascii", errors="replace") == source_digest(body):
            return hashlib.sha256(source).digest()
    return None


def needs_rebuild(previous, current):
    changed = {name for name in previous.keys() | current.keys() if previous.get(name) != current.get(name)}
    return any(current.get(name) is None or blender_saved_digest(name) != current[name] for name in changed)


def settings_assignment(source, key):
    tree = ast.parse(source)
    matches = [node for node in tree.body if isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == key for target in node.targets)]
    if len(matches) != 1 or len(matches[0].targets) != 1:
        raise ValueError(f"Settings must contain one plain assignment to {key}")
    assignment = matches[0]
    value = ast.literal_eval(assignment.value)
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be a dictionary of literal settings")
    return assignment, value


def read_settings(path, key):
    source = Path(path).read_bytes()
    return settings_assignment(source, key)[1], source_digest(source)


def save_settings(path, key, value, expected_digest):
    """Replace only the bound dictionary, preserving other settings/source."""
    path = Path(path)
    source = path.read_bytes()
    if source_digest(source) != expected_digest:
        raise ValueError(f"{path.name} changed in the editor; rerun to apply it before syncing Blender edits")
    assignment, _ = settings_assignment(source, key)
    lines = source.splitlines(keepends=True)
    node = assignment.value
    start = sum(map(len, lines[:node.lineno - 1])) + node.col_offset
    end = sum(map(len, lines[:node.end_lineno - 1])) + node.end_col_offset
    replacement = pprint.pformat(value, sort_dicts=False, width=100).encode("utf-8")
    body = source[:start] + replacement + source[end:]
    if body.startswith(SYNC_MARKER):
        body = body.partition(b"\n")[2]
    updated = SYNC_MARKER + source_digest(body).encode("ascii") + b"\n" + body
    compile(updated, str(path), "exec")
    # Recheck immediately before replacing, and use a same-directory atomic write.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.stem}-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(updated)
        temporary.chmod(path.stat().st_mode & 0o777)
        if source_digest(path.read_bytes()) != expected_digest:
            raise ValueError(f"{path.name} changed while syncing; rerun to apply the editor's values")
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
    return source_digest(updated)


def rounded(values):
    result = tuple(round(float(value), 6) for value in values)
    if not all(math.isfinite(value) for value in result):
        raise ValueError("Cannot save non-finite transform coordinates")
    return tuple(0.0 if value == 0 else value for value in result)


def capture_transform(target):
    mode = target.rotation_mode
    rotation = (target.rotation_quaternion if mode == "QUATERNION" else
                target.rotation_axis_angle if mode == "AXIS_ANGLE" else target.rotation_euler)
    return dict(location=rounded(target.location), rotation_mode=mode,
                rotation=rounded(rotation), scale=rounded(target.scale))


def identity_transform(values):
    rotation = ((1.0, 0.0, 0.0, 0.0) if values["rotation_mode"] == "QUATERNION" else
                (0.0, 0.0, 1.0, 0.0) if values["rotation_mode"] == "AXIS_ANGLE" else (0.0, 0.0, 0.0))
    return values["location"] == (0.0, 0.0, 0.0) and values["scale"] == (1.0, 1.0, 1.0) and values["rotation"] == rotation


def capture_bound_object(obj, template):
    import bpy

    values = copy.deepcopy(template)
    values["object"] = capture_transform(obj)
    if obj.type == "ARMATURE":
        height = float(obj.get("runner_sync_height", 1.0))
        if not math.isfinite(height) or height <= 0:
            raise ValueError("Sync height must be positive and finite")
        values["height"] = height
        editing = obj.mode == "EDIT"
        bones = obj.data.edit_bones if editing else obj.data.bones
        values["bones"] = {}
        for bone in bones:
            head = bone.head if editing else bone.head_local
            tail = bone.tail if editing else bone.tail_local
            roll = bone.roll if editing else bpy.types.Bone.AxisRollFromMatrix(bone.matrix_local.to_3x3())[1]
            values["bones"][bone.name] = dict(
                head=rounded(v / height for v in head), tail=rounded(v / height for v in tail),
                parent=bone.parent.name if bone.parent else None, connected=bool(bone.use_connect),
                roll=round(float(roll), 6),
            )
        if not editing:
            values["pose"] = {}
            for bone in obj.pose.bones:
                transform = capture_transform(bone)
                if not identity_transform(transform):
                    values["pose"][bone.name] = transform
    return values


def scene_is_busy():
    import bpy

    return any(window.screen.is_animation_playing or any(
        operator.bl_idname.startswith("TRANSFORM_OT_") for operator in window.modal_operators
    ) for window in bpy.context.window_manager.windows)


def poll_scene_sync(state, force=False):
    """Capture settled manual edits; return a timer interval."""
    import bpy

    now = time.monotonic()
    if scene_is_busy():
        for binding in state["bindings"]:
            binding["changed_at"] = now
        return 0.2
    for binding in state["bindings"]:
        try:
            objects = [obj for obj in bpy.context.scene.objects
                       if obj.get("runner_sync_file") == str(binding["path"])
                       and obj.get("runner_sync_key") == binding["key"]]
            if not objects:
                continue
            if len(objects) != 1:
                raise ValueError(f"Multiple objects use {binding['key']}; give duplicated objects their own settings binding")
            value = capture_bound_object(objects[0], binding["template"])
            if value == binding["saved"]:
                binding["pending"] = None
                continue
            if value != binding["pending"]:
                binding["pending"] = value
                binding["changed_at"] = now
            if not force and now - binding["changed_at"] < 0.6:
                continue
            old_digest = binding["digest"]
            digest = save_settings(binding["path"], binding["key"], value, old_digest)
            for other in state["bindings"]:
                if other["path"] == binding["path"] and other["digest"] == old_digest:
                    other["digest"] = digest
            binding.update(template=value, saved=value, pending=None, error=None)
            print(f"Blender → {binding['path'].name}: saved {binding['key']}", flush=True)
        except Exception as error:
            message = str(error)
            if binding.get("error") != message:
                print(f"Blender sync paused: {message}", flush=True)
                binding["error"] = message
    return 0.2


def stop_scene_sync(flush=False):
    import bpy

    state = bpy.app.driver_namespace.pop(SYNC_STATE_KEY, None)
    if state:
        if bpy.app.timers.is_registered(state["timer"]):
            bpy.app.timers.unregister(state["timer"])
        if flush:
            poll_scene_sync(state, force=True)


def start_scene_sync(root):
    """Watch only explicitly tagged objects; do not hold stale RNA pointers."""
    import bpy

    stop_scene_sync()
    state = {"bindings": []}
    used = set()
    for obj in bpy.context.scene.objects:
        if not obj.get("runner_sync_file") or not obj.get("runner_sync_key"):
            continue
        path = Path(obj["runner_sync_file"]).resolve()
        key = obj["runner_sync_key"]
        if not path.is_relative_to(root) or path.suffix != ".py":
            raise ValueError("Synced settings must be a Python file inside --project-root")
        if (path, key) in used:
            raise ValueError(f"Multiple objects use the same settings: {path.name}:{key}")
        used.add((path, key))
        template, digest = read_settings(path, key)
        state["bindings"].append(dict(path=path, key=key, template=template, digest=digest,
                                      saved=capture_bound_object(obj, template), pending=None, changed_at=0.0))
    if state["bindings"]:
        state["timer"] = lambda: poll_scene_sync(state)
        bpy.app.driver_namespace[SYNC_STATE_KEY] = state
        bpy.app.timers.register(state["timer"], first_interval=0.2)
        print("Two-way sync enabled for: " + ", ".join(f"{b['path'].name}:{b['key']}" for b in state["bindings"]), flush=True)


if __name__ == "__main__":
    arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if arguments[:1] == ["--runner-payload"]:
        # A failed startup script should leave Blender open so it can be fixed
        # and rerun through MCP, just like a failed run in watch mode.
        try:
            run_script(**json.loads(arguments[1]))
        except Exception:
            import traceback
            traceback.print_exc()
    else:
        main()
