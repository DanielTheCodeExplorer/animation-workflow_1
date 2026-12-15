# Fitting another character's hands

In Blender, connect the project MCP server and open the character file.
From the project root, replace `MyRig` with the armature object name.

```bash
python3 MCP/run.py characters/repair/repair_rig.py -- --rig MyRig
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

## Input requirements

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
/opt/blender/blender -b --factory-startup animation/cel_shaded_characters/comparison.blend --python-exit-code 1 -P tests/blender_hands.py -- --variants
```
