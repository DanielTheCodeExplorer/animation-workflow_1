# Generate an asset

Run local Hunyuan from the workflow root.

```bash
generate_character/.venv/bin/python generate_character/generate.py ~/Downloads/new_body.png
```

The model is saved under the HDD library root in `assets/library.json`, in
`parts/new_body/new_body.glb`. The workflow keeps `assets/parts/new_body/part.json`
and `part.png`. The JSON records the model path, reference picture and generation
settings. Use a distinct image filename for a new asset. Existing output files
are protected unless `--overwrite` is provided.

Use `--crop LEFT TOP RIGHT BOTTOM` to select one subject from a sheet.
Transparent reference pixels are thresholded to avoid reconstructing the backdrop.
The default settings are 40 steps and resolution 256. Generated meshes are
untextured and require fitting and refinement in Blender.

The local model repository is
`/mnt/HDD/Animation Workflow/Hunyuan3D-2.1`. Pass `--repo` to change it.
An NVIDIA CUDA GPU and the existing `generate_character/.venv` are required.
