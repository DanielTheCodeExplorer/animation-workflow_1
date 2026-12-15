# Build a batch of rigged characters

Start with unrigged GLBs. The first batch uses the two local Hunyuan outputs.
Copy [hunyuan.json](../animation/cel_shaded_characters/hunyuan.json) for a new
batch. Give each character a name, a GLB path, a height in metres, a skeleton
and a distinct output file. Paths are relative to the JSON file.

Run from the project root with Blender 5.2. This command replaces the two
generated character files, so choose fresh output paths to keep edits.

```bash
/opt/blender/blender -b --factory-startup --python-exit-code 1 -P characters/build.py -- animation/cel_shaded_characters/hunyuan.json --overwrite
```

The builder opens an empty project for each character, fits the bones, assigns
weights and saves an independent Blender file. Each file opens in Pose Mode.
If one build fails, earlier completed files are available. Omit `--overwrite`
to protect existing files.

## Choosing a skeleton

- Use `"skeleton": "standing"` for an upright humanoid facing Blender front
  with lowered arms clear of its torso and an open hand with a distinct thumb.
  The builder measures each limb from the mesh. It fits five fingers and can
  rebuild a fused block of four fingers. New surfaces need UV work if textured.
- For a creature, set `skeleton` to the path of a JSON layout. Start with
  [quadruped.json](quadruped.json) for a four-legged body facing negative Y.
  Adjust joint positions to match the proportions of the model. Reuse that
  layout for similarly shaped characters.

Each chain lists bone names and one more point than bones. Points are
`[x, y, z]` in the Blender bounding box, from 0 at its minimum to 1 at
its maximum. For example, `[0.5, 0.5, 0]` is the floor centre. Define one
root chain first and attach each additional chain to a previously named
parent bone. The builder inserts short, non-deforming links where the
child starts away from its parent's endpoint.

## Comparing the first pair

Open [comparison.blend](../animation/cel_shaded_characters/comparison.blend).
The scene already contains local copies of both Hunyuan rigs. To add the pair
to a comparison scene that only has the references, connect Blender MCP and run

```bash
python3 MCP/run.py animation/cel_shaded_characters/compare.py
```

The comparison script reuses existing scene copies by name. To bring in
another version, append its collection from the generated file in Blender.
