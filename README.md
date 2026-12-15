# Animation workflow

The new workflow is being built step by step, starting with a connection to an
already open Blender window. See [MCP setup and commands](MCP/README.md).

- `characters/` contains the existing assets, profiles and source recipes.
- `MCP/` connects to Blender, runs chosen Python scripts, and explicitly saves projects.
- `assets/` stores reusable props and objects.
- [`hunyuan/`](hunyuan/README.md) generates 3D meshes from pictures using the local Hunyuan3D model.
- `scenes/` stores premade environments, including existing background activity.
- `animation/` stores the `.blend` projects you create.
- `tests/test_mcp.py` checks the new connection. Other tests are archived-workflow
  reference and still depend on its former layout.
- `.vscode/tasks.json` provides Blender commands in VS Code's Run Task menu.
- `archive/character_workflow_v2/` contains the previous `tools/`, `workflow/`, `run_blender.py` and original README.
- Other folders in `archive/` contain earlier implementations.

The archived code expects its original project layout. Its commands and paths are historical reference, not commands for the current layout.

Character data has been left unchanged.
