# Blender connection

Keep Blender open beside your editor. Run a Python script in that window, view
the changes, then save the project when you want to keep them.

## Files

- `connection.py`: sends requests to the running add-on and returns output/errors.
  Running it directly checks the connection and prints the open project.
- `run.py`: reads a chosen `.py` or `.bpy` script and executes it in Blender.
- `save.py`: explicitly saves the complete `.blend` project.

These files are a local client for the existing Blender MCP add-on's JSON socket
interface. They do not install an add-on or create a new MCP server.

## Start the connection

1. Open Blender and your project. Keep the 3D viewport visible.
2. Enable the Blender MCP add-on. In its sidebar panel, start the connection
   (the button may say **Start MCP Server** or **Connect**, depending on version).
3. Use one connected Blender window for now. The default port is `9876`.
4. From this project's root, run:

```bash
python3 MCP/connection.py
```

Check that the printed project is the one you intend to edit. An unsaved project
is shown as `<unsaved>`. Connection failure reports an error; nothing opens a new
window. No external Python packages are required by these client scripts.

## Run your code

```bash
python3 MCP/run.py path/to/your_script.py
```

For a saved project, use `--blend` to verify the destination before running:

```bash
python3 MCP/run.py path/to/your_script.py --blend animation/my_project.blend
```

This checks the open file; it does not open or switch projects. The project path
is checked inside the same request that runs the script.

Script arguments go after `--`:

```bash
python3 MCP/run.py path/to/your_script.py -- --speed 2
```

The script runs as `__main__`, with `__file__` set. Its directory and this project's
root are available for imports, such as `from scenes.base_scene import setup_scene`.
Its working directory is the script's directory, so relative paths in
your script are relative to that directory. Use `import bpy` to access Blender.
The runner restores the working directory, import path and arguments afterward.
Imported helper modules use Python's normal cache; editing a helper may require
explicitly reloading that module in your script.

Nothing automatically deletes, creates or rebuilds scene objects. Your script
must find existing objects to update them; code that always creates objects will
still create duplicates on repeated runs. For example, if an object named
`Actor` already exists:

```python
import bpy

bpy.data.objects['Actor'].location.x = 3
```

Run the script again to set the same object's position again. The runner requests
a viewport redraw. Use Blender's timeline to play or scrub animations; playback
does not start automatically.

## Save your work

Press **Ctrl+S** in Blender, or save through the terminal:

```bash
# First save / Save As (relative to your terminal's working directory):
python3 MCP/save.py animation/my_project.blend

# Save the currently open project in place:
python3 MCP/save.py

# Require the intended project before saving:
python3 MCP/save.py --blend animation/my_project.blend
```

Saving writes the complete Blender project, including geometry, materials and
animation. It does not update the reusable character library or its JSON profiles.
Saving to a new path makes it the open project's path, like Blender's Save As.
Parent folders are created as needed. Replacing another existing project requires
`--overwrite`; saving the current project in place does not.

## VS Code and Blender extensions

In VS Code, open **Terminal → Run Task** and choose a **Blender:** task to check
the connection, run the current Python file, save, Save As, or list enabled
add-ons. Save your Python file before running; the task reads the file on disk.
These tasks use VS Code's built-in task system, not a new editor extension.

Blender add-ons/extensions must already be installed and enabled in Blender.
List their module identifiers with:

```bash
python3 MCP/connection.py --addons
```

Your scripts execute inside Blender, so they can call an enabled add-on's
documented Python API or registered `bpy.ops` operators. This is not a universal
add-on adapter: each tool has its own API and some operators require specific
selection, modes, or editor context. Listing an add-on does not verify that its
operations work. Choose a specific tool before adding integration code for it.

References: [VS Code tasks](https://code.visualstudio.com/docs/debugtest/tasks)
and [Blender operators](https://docs.blender.org/api/current/bpy.ops.html).

## Errors and limits

Errors return a nonzero terminal exit status and leave Blender open. Python syntax
is checked before sending. Runtime errors can leave earlier changes in the scene;
execution is not a transaction and does not automatically undo them.

`--port 9876` and `--timeout 30` are available on all commands. The connection is
local-only (`127.0.0.1`). If a request times out or disconnects, inspect Blender
before retrying: it may still have executed. Requests are never automatically
retried. Long scripts can pause the UI; increasing the timeout does not make them
faster. There is no watch mode or automatic saving in this first version.

## Tests

```bash
python3 -m unittest discover -s tests -p 'test_mcp.py' -v
```

The other tests in `tests/` belong to the archived workflow and still reference
its former layout.
