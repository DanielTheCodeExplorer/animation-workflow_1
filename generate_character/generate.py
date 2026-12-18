"""Generate a Blender-ready GLB from a single subject using local Hunyuan3D 2.1."""

import argparse
import os
import json
from pathlib import Path
import sys
import tempfile


PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_REPO = Path("/mnt/HDD/Animation Workflow/Hunyuan3D-2.1")


def prepare_image(path, background, crop=None):
    """Provide the foreground alpha mask expected by Hunyuan's image processor."""
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    if crop:
        left, top, right, bottom = crop
        if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
            raise ValueError(f"Crop must be inside the {image.width} × {image.height} image.")
        image = image.crop(crop)
    alpha = image.getchannel("A")
    if not alpha.getbbox():
        raise ValueError("The input image is fully transparent.")
    if alpha.getextrema()[0] == 255 and background == "auto":
        # For line art on a plain backdrop, estimate its colour from the corners.
        rgb = np.asarray(image, dtype=np.float32)[:, :, :3]
        n = max(1, min(image.size) // 30)
        corners = [patch.mean(axis=(0, 1)) for patch in
                   (rgb[:n, :n], rgb[-n:, :n], rgb[:n, -n:], rgb[-n:, -n:])]
        backdrop = np.median(corners, axis=0)
        distance = np.linalg.norm(rgb - backdrop, axis=2)
        mask = np.clip((distance - 24) / 24, 0, 1)
        coverage = (mask > 0.5).mean()
        if not 0.005 < coverage < 0.94 or np.max(np.abs(corners - backdrop)) > 45:
            raise ValueError("Use a transparent PNG or --background keep for a complex backdrop.")
        image.putalpha(Image.fromarray((mask * 255).astype(np.uint8)))
    # Hunyuan treats every nonzero alpha as foreground. Remove faint background
    # transparency so it cannot become a rectangular slab in the generated mesh.
    image.putalpha(image.getchannel("A").point(lambda value: 255 if value >= 128 else 0))
    if not image.getchannel("A").getbbox():
        raise ValueError("No foreground remains after thresholding the alpha mask.")
    return image


def load_model(repo):
    model = repo / "models" / "hunyuan3d-dit-v2-1"
    weights = model / "model.fp16.ckpt"
    config = model / "config.yaml"
    for path in (repo / "hy3dshape" / "hy3dshape" / "pipelines.py", weights, config):
        if not path.is_file():
            raise FileNotFoundError(f"Missing {path}. Set --repo to your Hunyuan3D-2.1 folder.")

    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.path.insert(0, str(repo / "hy3dshape"))
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("A CUDA GPU is required. Check nvidia-smi and the Python environment.")
    from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline

    print(f"Loading {weights.name} on {torch.cuda.get_device_name()}", flush=True)
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_single_file(
        str(weights), str(config), device="cuda", dtype=torch.float16
    )
    for module in (pipeline.model, pipeline.conditioner, pipeline.vae):
        module.eval()
    return pipeline


def generate(pipeline, image, args):
    import numpy as np
    import torch

    generator = torch.Generator(device="cuda").manual_seed(args.seed)
    mesh = pipeline(
        image=image, generator=generator, num_inference_steps=args.steps,
        octree_resolution=args.resolution, num_chunks=8000,
        enable_pbar=sys.stderr.isatty(),
    )[0]
    if mesh is None or mesh.is_empty or not np.isfinite(mesh.vertices).all():
        raise ValueError("Hunyuan returned an empty or invalid mesh. Check the subject mask.")
    return mesh


def save_mesh(mesh, output, overwrite):
    """Verify a complete GLB before publishing it at the requested path."""
    import trimesh

    # Marching cubes can leave collapsed triangles that Blender discards on import.
    valid = mesh.area_faces > 0
    if not valid.any():
        raise ValueError("The generated mesh has no usable triangles.")
    if not valid.all():
        mesh.update_faces(valid)
        mesh.remove_unreferenced_vertices()

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        temp = Path(folder) / "mesh.glb"
        mesh.export(str(temp))
        check = trimesh.load(str(temp), force="mesh", process=False)
        if len(check.faces) != len(mesh.faces):
            raise ValueError("GLB verification failed. Face counts differ.")
        if overwrite:
            temp.replace(output)
        else:
            os.link(temp, output)
    print(f"Saved {output} ({len(mesh.vertices):,} vertices, {len(mesh.faces):,} faces)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="A front or three-quarter view of one subject")
    parser.add_argument("-o", "--output", type=Path,
                        help="Model path in its own asset folder (default assets/<image>/<image>.glb)")
    parser.add_argument("--description", default="", help="Describe the asset for its JSON metadata")
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    parser.add_argument("--steps", type=int, default=40)
    parser.add_argument("--resolution", type=int, choices=(128, 256, 384, 512), default=256)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--crop", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                        help="Use one view from a sheet, in pixels from the upper left.")
    parser.add_argument("--background", choices=("auto", "keep"), default="auto",
                        help="Auto masks a plain backdrop. Existing transparency is always respected.")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    source = args.image.expanduser().resolve()
    library = Path(json.loads((PROJECT/"assets/library.json").read_text())["root"])
    output = args.output or library / "parts" / source.stem / (source.stem + ".glb")
    output = output.expanduser().absolute()
    if source.suffix.lower() in {".fbx", ".glb", ".obj", ".blend"}:
        parser.error("That file is already a 3D model. Supply a picture of the model instead.")
    if output.suffix.lower() != ".glb" or source == output.resolve():
        parser.error("Choose a new .glb output path.")
    if output.exists() and not args.overwrite:
        parser.error(f"{output} exists. Choose another -o path or pass --overwrite.")
    if args.steps < 1:
        parser.error("--steps must be positive.")
    try:
        image = prepare_image(source, args.background, args.crop)
        pipeline = load_model(args.repo.expanduser().resolve())
        print(f"Generating {source.name} at resolution {args.resolution}", flush=True)
        mesh = generate(pipeline, image, args)
        sys.path.insert(0, str(PROJECT))
        try:
            from generate_character.asset import package
        finally:
            sys.path.pop(0)
        package(mesh, output, source, {
            'crop_pixels': args.crop,
            'steps': args.steps,
            'resolution': args.resolution,
            'seed': args.seed,
            'background': args.background,
        }, overwrite=args.overwrite, description=args.description)
    except ImportError as error:
        parser.exit(1, f"{error}\nUse the Hunyuan environment described in generate_character/README.md.\n")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Generation failed: {error}\n")


if __name__ == "__main__":
    main()
