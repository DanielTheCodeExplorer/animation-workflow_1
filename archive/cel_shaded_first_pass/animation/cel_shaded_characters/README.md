# Cel-shaded character showcase

Open `cel-shaded male and female.blend`. Its active scene, **Cel-shaded Characters**,
displays both new characters side by side, with camera, lighting and a studio floor.
`preview.png` is a local Eevee render of the scene.

`showcase.py` builds the characters using `characters/cel_shaded/build.py`. Run it
in a project without an existing **Cel-shaded Characters** scene:

```bash
python3 MCP/run.py animation/cel_shaded_characters/showcase.py --timeout 120
```

It builds new character assets but does not automatically save the showcase.
To save:

```bash
python3 MCP/save.py 'animation/cel_shaded_characters/cel-shaded male and female.blend'
```

The earlier animation scene stays present in the live project. The original
idle-to-walk file and reusable base scene are not overwritten.
