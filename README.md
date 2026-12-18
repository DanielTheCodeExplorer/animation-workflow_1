# Animation workflow

The new workflow is being built step by step, starting with a connection to an
already open Blender window. See [MCP setup and commands](blender_connection/README.md).

- [`scripts/`](scripts/README.md) contains character rigging and coloring code.
- `blender_connection/` connects to Blender, runs chosen Python scripts, and explicitly saves projects.
- [assets/](assets/README.md) holds metadata and previews for the HDD library.
  [Edit the character](scripts/README.md#editing-a-library-character) in its library file.
  Animation 2 links it for posing and motion.
- `generate_character/` generates 3D meshes from pictures using the local Hunyuan3D model.
- `scenes/` stores premade environments, including existing background activity.
- `animation/` stores projects with one `.blend`, one `.bpy` script and
  a `metadata/` folder containing JSON settings and `references/`.
- [Workflow and next-session notes](docs/animation_workflow.md) document the current comparison.
- `tests/test_mcp.py` checks the new connection. Other tests are archived-workflow
  reference and still depend on its former layout.
- `.vscode/tasks.json` provides Blender commands in VS Code's Run Task menu.
- `archive/character_workflow_v2/` contains the previous `tools/`, `workflow/`, `run_blender.py` and original README.
- Other folders in `archive/` contain earlier implementations.

The archived code expects its original project layout. Its commands and paths are historical reference, not commands for the current layout.

The former character folder layout and remaining source notes are archived in
`archive/characters_layout_history/`. The current model files live in the HDD asset library.
