# Character scripts

`rigging/fit_character.py` builds a rig. `rigging/capture_fit.py` records its joints
in the character JSON. `rigging/fine_tune.py` applies those joints to the open rig.
See the [rigging guide](rigging/README.md) for the Blender commands.

Start with unrigged GLBs. The first batch uses the two local Hunyuan outputs.
Copy [hunyuan.json](config/hunyuan.json) for a new
batch. Give each character a name, a GLB path, a height in metres, a skeleton
and a distinct output file. Paths are relative to the JSON file.

Run from the project root with Blender 5.2. This command replaces the two
generated character files, so choose fresh output paths to keep edits.

```bash
/opt/blender/blender -b --factory-startup --python-exit-code 1 -P scripts/rigging/fit_character.py -- scripts/config/hunyuan.json --overwrite
```

The builder opens an empty project for each character, fits the bones, assigns
weights and saves an independent Blender file with JSON metadata, a preview
and a `parts/` folder under `assets/`. Each file opens in Pose Mode.
If one build fails, earlier completed files are available. Omit `--overwrite`
to protect existing files.

## Choosing a skeleton

- Use `"skeleton": "standing"` for an upright humanoid facing Blender front
  with lowered arms clear of its torso and an open hand with a distinct thumb.
  The builder measures each limb from the mesh. It fits five fingers and can
  rebuild a fused block of four fingers. New surfaces need UV work if textured.
- For a creature, set `skeleton` to the path of a JSON layout.
  Adjust joint positions to match the proportions of the model. Reuse that
  layout for similarly shaped characters.

Each chain lists bone names and one more point than bones. Points are
`[x, y, z]` in the Blender bounding box, from 0 at its minimum to 1 at
its maximum. For example, `[0.5, 0.5, 0]` is the floor centre. Define one
root chain first and attach each additional chain to a previously named
parent bone. The builder inserts short, non-deforming links where the
child starts away from its parent's endpoint.

## Comparing the first pair

Open [motion_test.blend](../animation/animation_1/motion_test.blend).

## Coloring

Run the existing comparison palette on the open animation with this command.

```bash
python3 blender_connection/run.py scripts/color_assets.py --blend animation/animation_1/motion_test.blend
```

The current palette is provisional. It uses the four comparison model names
and their measured face positions. General palette configuration is future work.

## Planned work

`break_character.py` is planned for separating character models into parts.
`create_character.py` is planned for character creation from images, files or
assembled assets. Both await the asset-by-asset design discussion.

## Editing a library character

Open the HDD file named by `assets/characters/hunyuan_female/character.json`.
The assembled character lives in the **Hunyuan Female** collection. The hidden
**Source parts** collection holds the loose originals, including the unused wraps.
Only the assembled collection appears in Animation 2.

1. Select `female_body` in Object Mode. Open **Object Data Properties → Shape Keys**.
2. Change **Shape - Waist width**, for example. Zero restores that dimension. The
   23 shared controls and 13 left/right pairs combine. L means the character's left.
   Use **Shape - Knee width** for the body. On `female_trousers fitted`, use
   **Fit - Knee room** and **Fit - Calf width** for independent clothing adjustments.
   Both have L and R versions. Other clothing sliders with drivers follow the body.
3. With the character file connected to Blender, run the following from the project root.
   This fits the rest bones and records the sliders and skeleton in the character JSON.

```bash
python3 blender_connection/run.py scripts/shape_body.py -- --save-shape
```

4. Save the character with **Ctrl+S**. Reopen Animation 2 to pick up changes.
   To refresh an already open, connected animation, switch to Object Mode and run

```bash
python3 blender_connection/run.py animation/animation_2/animation_2.bpy
```

In the animation, select `female_body rig` and use Pose Mode. The rig is a Blender
library override. Geometry comes from the HDD and the scene keeps its own actions,
poses and placement. Keep the library collection and bone names stable.

Use `--fit-bones` instead of `--save-shape` to skip writing defaults.
Use `--rig-body` on a fresh unbound standing assembly. Choose the body with
`--body` if a record has no body name. Manual rest-bone edits stop automatic
refitting. Check foot contact and cloth clipping after large changes.

### Adapting another body

Use `scripts.shape_body.install(body, profile)` with a character JSON path.
The default template assumes a standing body facing -Y with arms down and
local Z up. Set `body_shape.landmarks` as fractions of height before installing.
The installer enables **Shape Key Edit Mode** so the visible mesh follows the
current slider mix. Leave **Show Only Shape Key** off. Select **Basis** before
editing the base mesh, or select a specific key to sculpt that variation. Edits to a
shape key affect that mesh. Bones and clothes still use the profile geometry.

Add named ellipsoids under `body_shape.regions` for unusual features. Choose
`custom` to omit human sliders entirely. The example stretches the positive X
end of a mesh. Center, pivot and radius are fractions of each bounding box
dimension. Scale selects the axes affected by the slider.

```json
{
  "body_shape": {
    "template": "custom",
    "regions": {
      "Tail": {
        "center": [0.9, 0.5, 0.5],
        "radius": [0.45, 0.35, 0.35],
        "pivot": [0.55, 0.5, 0.5],
        "scale": [1, 0, 0]
      }
    }
  }
}
```

Custom anatomy needs an existing neutral armature for `fit_bones(body, profile)`.
Automatic skeleton creation assumes a standing humanoid with separated arms.

### Checking slider ranges

Run the audit on a saved character in background Blender. Set the model path
and body name for each character. The script resets sliders in memory, tests
each control at both limits, checks its followers, then checks the neutral pose.
It writes a CSV and exits with an error if any endpoint needs attention.

```bash
/opt/blender/blender -b --factory-startup "/mnt/HDD/Animation Workflow/Asset Library/characters/hunyuan_female/hunyuan-female-assembled.blend" --python-exit-code 1 -P scripts/audit_shapes.py -- --body female_body --output /tmp/shapes.csv --suggest-limits
```

- Width and depth use the same mesh points at each end of the test. Length,
  height and slope use signed travel. Changes are expressed as a percentage of
  neutral height. Peak movement is in local mesh units.
- Each row counts moving vertices and opposite-side movement beyond a central
  band of 1.5% of body height. Edge ratios below 0.5 or above 2 flag local
  compression or stretching. Edges shorter than 0.001% of mesh span are excluded.
- On Mixamo bodies the audit also checks for extra triangle intersections
  between lower arms and the lower body. Empty contact fields mean the check
  was unavailable. Inspect garment clearance and combinations in poses manually.
- A suggested limit is a smaller value that passed a retest. Enter the bounds
  under `body_shape.limits` in the character JSON, for example
  `"Hips width": [-0.25, 0.10]`. Keep the left and right limits consistent
  when symmetry matters. Run the audit again after saving.

Use `--rebuild-shapes` with `scripts/shape_body.py` on a backed-up character to
recalculate generated keys from the neutral mesh and the profile. This replaces
manual sculpting on those keys. The regular editing command preserves existing
key geometry. The standing template works best with separated, relaxed arms.
