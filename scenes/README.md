# Reusable scenes

- `base_scene/base_scene.py` defines the reusable camera, lighting and timeline setup.
- `base_scene/base_scene.blend` is the saved empty scene with that setup.

`animation/base_scene.py` imports `setup_scene` with a normal Python import:

```python
from scenes.base_scene.base_scene import setup_scene

setup_scene()
```

It currently
uses the scene code, rather than appending objects from the saved `.blend`.
Imported modules use Python's normal cache (see `MCP/README.md`).

Edit camera and lighting settings here. Animation project assembly belongs in
`animation/`. Other premade environments can be stored here as `.blend` files.
