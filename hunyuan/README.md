# Picture to 3D

Run this from the project root in a regular terminal. Give it one subject on a plain background or a transparent PNG.

```bash
hunyuan/.venv/bin/python hunyuan/generate.py ~/Downloads/female-front.png
```

The result goes to `assets/generated/female-front.glb`. In Blender, use **File → Import → glTF 2.0**. The output is an untextured mesh without a rig. Hunyuan estimates depth and hidden surfaces from the selected view.

## Character sheets

The two example sheets live in `assets/generated/references/`. Use `--crop` to select a single view. The four numbers are the left, top, right and bottom pixel coordinates, measured from the upper left. These examples take the front views.

```bash
hunyuan/.venv/bin/python hunyuan/generate.py assets/generated/references/female-character-sheet.png --crop 4 96 279 882 -o assets/generated/female.glb
hunyuan/.venv/bin/python hunyuan/generate.py assets/generated/references/male-character-sheet.png --crop 0 92 310 882 -o assets/generated/male.glb
```

Choose a different output path to keep multiple versions. Add `--overwrite` to replace an existing GLB. For a faster draft, try `--resolution 128 --steps 25`. The defaults are 256, 40 steps and seed 42.

The script keeps existing transparency. For opaque pictures it estimates the background from the four corners. Busy scenes and subjects with similar colors to their backdrop work best with a transparent input. Use `--background keep` to pass the whole image through.

## Environment

The project uses a dedicated Python 3.12 environment on Linux with an NVIDIA GPU. To create it on a fresh checkout, run

```bash
uv venv --python 3.12 hunyuan/.venv
uv pip install --python hunyuan/.venv/bin/python -r hunyuan/requirements.txt
```

The default repository is `/mnt/HDD/Animation Workflow/Hunyuan3D-2.1`. Use `--repo "/another/path"` to change it. It must contain the `hy3dshape/` code and both `config.yaml` and `model.fp16.ckpt` in `models/hunyuan3d-dit-v2-1/`. The script runs shape inference locally using those files.
