# Rigging

Each character keeps its own rest skeleton in its existing asset JSON.

| Script | Job |
| --- | --- |
| `fit_character.py` | Build a weighted rig from a GLB and save its fit with the Blender asset. |
| `capture_fit.py` | Record joint positions and bone roll from Blender or measure a GLB. |
| `fine_tune.py --asset` | Apply the recorded fit to a matching rig in Blender. |

## Adjust an existing character

Open the character's own Blender file, connect MCP and run commands from the
project root. In Edit Mode, move a joint to the correct position. Capture it
with this command. Omit `--replace` for a character's first capture.

```bash
python3 blender_connection/run.py scripts/rigging/capture_fit.py -- --replace
```

This writes only the JSON. Pose Mode animation and object placement are
excluded. To restore the saved fit or apply edits made directly in the JSON,
run this command.

```bash
python3 blender_connection/run.py scripts/rigging/fine_tune.py -- --asset
```

Inspect the result in Pose Mode. Save the Blender file with Ctrl S when ready.
Existing skin weights stay on the mesh. For a standing, single-mesh Mixamo
character with a cleared pose, add `--reweight` to recalculate body weights
while keeping the fitted fingers. Test this on a copy first.

For a scene with several characters, specify the asset JSON. The saved rig
name selects the character. Add `--rig NAME` for a renamed instance.

```bash
python3 blender_connection/run.py scripts/rigging/fine_tune.py -- --asset "assets/characters/cel_shaded_female/character.json"
```

## What to edit

Under `skeleton.bones`, each `tail` is the bone endpoint in local XYZ coordinates.
For example, the left elbow is the `tail` of `mixamorig:LeftArm`. A connected
forearm starts at that point automatically. Unconnected bones store their own
`head`. Older bot profiles also store connected heads and require both values
to agree. `roll` is in radians. Names, parents, connection and deformation flags
must match the existing skeleton. Use Edit Mode for changes to the hierarchy
and capture again. Skin weights, mesh edits and animation stay in Blender.

## Measure an unrigged GLB

The [batch builder](../README.md) records the fit when it creates a rig.
To get an editable starting fit in the source JSON before building, run this
on a new asset, substituting its path and intended height in metres.

```bash
/opt/blender/blender -b --factory-startup --python-exit-code 1 -P scripts/rigging/capture_fit.py -- --asset "assets/parts/new_body/part.json" --height 1.9
```

The example already has a fit. Use `--replace` only to discard previous joint
edits. Measurement runs in memory and leaves the GLB unrigged. The default
standing template assumes separated arms, lowered hands and distinct thumbs.
For other anatomy supply `--skeleton` with a suitable custom layout JSON.

The builder measures the body and hands, applies the saved joint positions
and then computes skin weights. A batch entry's optional `profile` path takes
priority, followed by the existing output JSON when rebuilding, then the
source GLB's JSON. With no profile, it uses the measured joints. Keep templates
and rest orientations consistent. Rebuilding recreates geometry and weights,
so save a separate copy of manual mesh edits.

## Verify saved fits

This background test replays the saved fits, moves an elbow in Edit Mode,
saves to temporary JSON and checks that applying it restores the change.

```bash
/opt/blender/blender -b --factory-startup --python-exit-code 1 -P tests/blender_fit_profiles.py
```

## Fine-tune an existing character's hands

In Blender, connect the project MCP server and open the character file.
From the project root, replace `MyRig` with the armature object name.

```bash
python3 blender_connection/run.py scripts/rigging/fine_tune.py -- --rig MyRig
```

The script fits both hands and enters Pose Mode. Select a finger joint and
press `R X X 30 Enter` to curl it. Use `Alt R` to reset its rotation.
Save with Ctrl S after checking the result. A finger starts at its own knuckle
and follows the hand through parenting. Each subsequent joint shares a pivot
with its parent.

- Repeat `--rig` for more characters. With no names, the script targets the
  cel-shaded armatures in the current scene.
- Add `--split-fingers` to rebuild a fused block of four fingers with a
  separate thumb. Use a copy because this changes topology and new faces
  need UV work on textured models. Existing separate digits keep their geometry.
- Add `--refit` after changing the hand shape to replace previous hand
  weights and reposition joints. Normal reruns keep the existing fit.
- Add `--save` to save the open Blender file after fitting.

### Hand fitting requirements

Use a single-user armature and a single weighted body mesh without shape keys.
The script uses the existing forearm and hand weights to locate each hand.
It expects Mixamo names such as `mixamorig:LeftHandIndex1` with four bones
per finger. The relaxed rest pose needs a distinguishable thumb and fingers
that point approximately along the hand bone. Closed fists, partially fused
fingers and unusual hand layouts may require manual fitting. Raw Hunyuan
meshes need initial rigging and skin weights first.

## Verify movement

Run the Blender test from the project root. It checks each finger, wrist,
forearm and upper arm on the saved rigs and on resized and rotated copies.
It runs in memory without saving the test poses.

```bash
/opt/blender/blender -b --factory-startup animation/animation_1/motion_test.blend --python-exit-code 1 -P tests/blender_hands.py -- --variants
```
