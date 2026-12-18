# X-Bot actions

These are copies of existing Mixamo FBX files. The originals and X-Bot's
`asset.blend` and `profile.json` have not been changed.

| File | Original filename | Imported frames | Preview rate |
| --- | --- | --- | --- |
| `idle.fbx` | `him_idle.fbx` | 1–299 | 30 fps |
| `walk.fbx` | `Walking.fbx` | 1–32 | 30 fps |

Source directory: `/mnt/HDD/Animation Workflow/Blender/Animations/Mixamo animations/`.

## Compatibility check

Checked in background Blender 5.2.3 using X-Bot's saved asset. Both files import
one animated armature with the same 65 bone names as X-Bot, including the
`mixamorig:` prefix. Rig scale and rotation match. Rest-bone positions differ,
so matching names should not be treated as proof of exact rig equivalence.

Each imported action was assigned to X-Bot with its Blender action slot. The
start, middle and end frames were evaluated; X-Bot's mesh moved and had finite
bounds. Middle-frame rendered previews showed recognizable idle/walking poses.
This is a sampled compatibility check, not a complete review of foot sliding,
loop blending, or deformation throughout every frame. Preview timing was 30 fps.

`idle.fbx` contains no meshes. `walk.fbx` includes two meshes as well as its rig:
use its armature action on X-Bot and discard the imported source character objects
after preserving the action. Importing the walking FBX directly also imports
those extra objects; the copied file has deliberately not been modified.

## Use from an animation project

```python
from characters.xbot.xbot import load_xbot
from characters.xbot.actions import load_action

xbot = load_xbot()
idle = load_action('idle', xbot)
walk = load_action('walk', xbot)
```

`load.py` imports each FBX once and keeps only its action. Imported source rigs
and meshes are removed, leaving X-Bot as the only character. Later runs reuse
the same action data. Replacing a source FBX requires reimporting its action;
the loader does not watch source files for changes.

`animation/test/idle_to_walk.bpy` decides the order and timing using two NLA tracks:
idle from frames 1–61; walking from 51–175 with a 10-frame fade-in and four cycles.
At 30 fps this gives two seconds of idle with the transition starting slightly
before its end. The walking clip is a walk-in-place cycle; moving the character
through the scene is a separate step.

Checked in the connected Blender window: idle, blend and walking frames evaluate;
rerunning preserves object/action identities and leaves exactly two sequence tracks.
Rendered viewport samples were visually reviewed. This is a simple action blend,
not foot-locked retargeting. The saved character asset and source FBXs are unchanged.

The X-Bot loader currently uses the prepared asset as saved, not profile overrides.
The sequence updates its own tracks on rerun; other tracks remain and can affect
the result. The script does not automatically start playback. Press Space over
Blender's timeline/3D view to preview.
