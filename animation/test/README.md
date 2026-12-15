# Animation projects

`idle_to_walk.py` assembles the animation project using normal Python imports:

- `scenes/base_scene/base_scene.py`: camera, lighting and timeline defaults.
- `characters/xbot/xbot.py`: X-Bot's prepared asset, loaded once and reused.
- `characters/xbot/actions/`: local idle/walk FBXs and the action loader.

The animation script defines the idle-to-walk sequence. Change `IDLE_FRAMES`,
`WALK_CYCLES` and `BLEND_FRAMES` there to adjust it. `animation/test/idle_to_walk.blend`
is the saved project; the reusable empty scene in `scenes/` remains unchanged.

Run from the project root:

```bash
python3 MCP/run.py animation/test/idle_to_walk.py
```

Change the settings in `scenes/base_scene/base_scene.py` and run again to update the same
camera and light. The first run removes the object named `Cube` from the active
scene (the startup cube). Subsequent runs leave added components alone. Run the
initial setup in a new project, not an existing populated scene.

The script loads X-Bot and sets up frames 1–175 at 30 fps: idle, a 10-frame blend,
then four walk-in-place cycles. Press Space in the viewport/timeline to play.
Rerunning reuses the character/actions and replaces only this sequence's tracks.
The script does not open a file, start playback, or save automatically. First save:

```bash
python3 MCP/save.py animation/test/idle_to_walk.blend
```

Afterward, use Ctrl+S in Blender or `python3 MCP/save.py`. Editing the Python file
does not change the saved `.blend` until you run the script and save again.

Once saved, you can check the project before running:

```bash
python3 MCP/run.py animation/test/idle_to_walk.py --blend animation/test/idle_to_walk.blend
```
