# Base scene

A reusable starting scene with a camera and a single area light, ready for
adding characters, props and environments.

- The camera sits at `(4, -6, 3)` and looks toward `(0, 0, 1)`.
- A soft disk-shaped area light sits at `(2, -3, 5)`, with 1000 W power
  and a size of 4 m.
- The timeline runs from frame 1 to 250 at 30 frames per second.

Open `base_scene.blend` to use the saved scene. The `base_scene.py` script
defines the setup and updates the named camera and light when rerun. Its
first run removes Blender's startup cube. Added scene components are retained
on subsequent runs.

Animation scripts can call the setup with this import.

```python
from scenes.base_scene.base_scene import setup_scene

setup_scene()
```

Change the settings at the top of `base_scene.py`, run it in Blender and save
the project to keep the changes. Animation sequencing belongs in `animation/`.
