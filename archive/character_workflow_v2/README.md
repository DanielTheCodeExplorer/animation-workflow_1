# Animation workflow

This project is being built one stage at a time. The implemented stage is
**character preparation, loading and static state saving**. Animation authoring,
retargeting and rendering are future stages, not features implemented by this
refactor. The Blender runner is independent of character naming or source formats.

## Structure

```text
run_blender.py                  # open/reuse Blender; run/watch Python or profile JSON
characters/                    # character library: one self-contained bundle per ID
  xbot/
    source.json                # optional rebuild recipe; points to original source
    asset.blend                # reusable geometry, rig, skin weights and materials
    profile.json               # editable size, transforms, rest bones, pose and parts
  ybot/
    source.json
    asset.blend
    profile.json
workflow/
  characters/                  # shared character stage of the larger workflow
    profiles.py                # JSON validation, library discovery and file writing
    scene.py                   # generic Blender transforms, skeletons and instances
    loading.py                 # load a bundle; capture/save a loaded instance
    preparation.py             # choose an importer and produce a portable bundle
    adapters/
      fbx.py                   # arbitrary rigged FBX, with optional source mappings
      blend.py                 # existing Blender collection, with optional mappings
      mixamo_bot.py            # segmented robot source convention used by our examples
tools/                        # commands, rather than character-specific scripts
  load_character.py
  save_character.py
  bake_characters.py
tests/
archive/                      # previous implementations and original saved data
```

There is no separate Python builder/loader file per character. X-Bot and Y-Bot
are library examples. Character IDs, primary rig names, bone counts, body-region
names and optional anatomical role mappings come from data.

## Load and watch a character

```bash
python3 run_blender.py characters/xbot/profile.json --watch
```

To switch, stop the old watcher with Ctrl+C, then run another profile:

```bash
python3 run_blender.py characters/ybot/profile.json --watch
```

The default behavior resets the active scene, preserving one Blender window.
The root and rig are named `<instance>.root` and `<instance>.rig`. Move the root
to move everything, and select the rig to pose it. Saving JSON or shared Python
code reloads the chosen profile. Changes to another profile do not select it.
Ctrl+C stops watching and leaves Blender open.

The generic tool is equivalent:

```bash
python3 run_blender.py tools/load_character.py -- --profile characters/ybot/profile.json
```

The runner watches the project by default, excluding archive/output/cache folders.
It requires Blender MCP to reuse the open window. `--blender`, `BLENDER_PATH`,
`--port`, `--timeout` and `--project-root` remain available; see `--help`.

## Profiles versus assets versus source recipes

- **`asset.blend`** holds the body geometry, materials, UVs, skin weights and rig.
- **`profile.json`** describes how to load/configure that asset. Its relative
  asset path makes a bundle movable as a unit. A checksum verifies its asset.
- **`source.json`** is only needed to prepare/rebuild the asset from an original
  source. Normal loading never imports a source adapter or reads the original FBX.

The profile schema is version 2. It contains a general `character_id`,
`display_name`, `asset`, `height`, root `object` transform, `rig_transform`,
`skeleton`, `pose`, `components`, optional `roles` and descriptive `metadata`.
Stable object IDs in the asset map profile references to objects even if Blender
adds name suffixes. Component membership is explicit object IDs, not a name rule
based on the character ID. Roles map semantic names such as `left_hand` to the
character's actual bones; they are optional and do not require a fixed anatomy.

Skeleton coordinates use **armature-local units**, before rig/root transforms.
Euler rotation and bone roll use radians; quaternion components are WXYZ.
The final root scale combines base import scale, the height ratio and profile
`object.scale`. Missing parent bones and parent cycles are rejected.

Start with `height`, `object.location`, or a component's `visible` flag. Bone
rest edits change the skeleton structure, while `pose` stores local posing
channels separately. The current profile design designates one primary armature;
complex characters requiring multiple independently controlled rigs would need
an extension to that contract. It makes no assumption about 65 bones or 19 parts.

## Multiple instances

A character/profile ID identifies library data; an instance ID identifies a
particular copy in the scene. Replacing one instance leaves other copies intact.

```bash
python3 run_blender.py characters/xbot/profile.json -- --instance actor_one
python3 run_blender.py characters/xbot/profile.json --keep-scene -- --instance actor_two --location 2 0 0
```

Without `--keep-scene`, the runner resets the active scene before loading. With
it, the loader replaces only the chosen instance. The default instance ID is the
profile's `character_id`.

## Save static adjustments

```bash
python3 run_blender.py tools/save_character.py --keep-scene -- --profile characters/xbot/profile.json --instance actor_one
```

This is an explicit save of root/rig transforms, rest bones, pose and visibility.
Choose an instance if several copies of the same profile are loaded. It does not
save animation keyframes, evaluated constraints/IK results, mesh-vertex edits or
material changes. Those need their own asset/animation persistence stage. A
running watcher may reload the chosen character after it sees the saved JSON.

## Add a new character using data

Create `characters/<new_id>/source.json`. For a rigged FBX:

```json
{
  "character_id": "new_actor",
  "display_name": "New Actor",
  "adapter": "fbx",
  "file": "/path/to/character.fbx",
  "height": 1.8
}
```

The generic FBX importer keeps the existing geometry and skinning. By default,
each original mesh becomes a component. Optionally provide `rig` to choose the
primary armature and `components` to group source mesh names into your own
regions. No Mixamo bone names are required.

For a Blender library, use `adapter: "blend"`, a `file` path and `collection`.
Optional `rig`, `components` and `roles` configure its mapping. The `mixamo_bot`
adapter is specifically for the segmented source robot family; its anatomical
classification rules do not apply to other characters.

Prepare the new bundle, then run its resulting profile:

```bash
python3 run_blender.py tools/bake_characters.py -- --source characters/new_actor/source.json
python3 run_blender.py characters/new_actor/profile.json --watch
```

An existing source format needs only data; a genuinely new import convention
needs an adapter registered in `preparation.py`. Rebuilding an existing bundle
requires `--force`, which replaces its asset and edited profile. Preserve profiles
you want to retain before rebaking. Source paths are relative to `source.json`
unless absolute. Source recipe paths are not needed during normal loading.

## Migration and validation

Previous `code/create_xbot.py`, `code/create_ybot.py`, `components/`, `settings/`
and saved assets are preserved in `archive/character_system_v1/`. The active
library preserves the prior profile transforms, skeletons and poses. Old run
commands must be replaced with the new `characters/<id>/profile.json` paths.
Old watchers should be stopped and restarted after this reorganization.

```bash
python3 -m unittest discover -s tests -v
```

Blender-specific tests skip in system Python. Inside Blender they check cached
asset fidelity, JSON save/load, independent instances and a third synthetic
character with three unrelated bone names and one body region, prepared through
both Blender-collection and generic FBX adapters. This demonstrates a reusable
character stage rather than an X/Y-only loader.
