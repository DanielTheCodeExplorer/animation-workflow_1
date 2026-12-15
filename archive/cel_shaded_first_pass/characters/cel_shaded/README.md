# Cel-shaded character first pass

`build.py` builds the supplied reference's female and male designs on the existing
X-Bot and Y-Bot skeletons, respectively. The original assets are not edited.

- `characters/cel_shaded_female/cel-shaded female.blend`
- `characters/cel_shaded_male/cel-shaded male.blend`

Each character file opens independently with a preview camera and lighting.
To reuse the character, append its named character collection; the preview camera
and light are outside that collection. Both rigs retain 65 Mixamo bones.

The generated skin, wrap tunics, trousers, cuffs, faces and hairstyles carry
weights for the original skeleton. The original weighted hands and feet are
retained. The base robot's other meshes are hidden, and the new surfaces sit on
top of its skeleton. Hidden source parts remain in the character collection for
reference. The relaxed arm pose does not change the original rest skeleton.

Materials use Shader to RGB with three lighting bands and inverted ink shells.
Use Eevee for these shaders; they are not Cycles-compatible toon materials.

The showcase script is `animation/cel_shaded_characters/showcase.py`.
It creates a separate scene and stops existing playback to show both characters.
It does not overwrite the idle-to-walk project. Its builder is intended for a
new showcase; it refuses to replace an existing showcase scene automatically.

This is a procedural modeling first pass. Silhouettes, face proportions, shoulder
connections, clothing folds and finger detail still need artistic refinement to
match the reference closely. It has no facial-expression rig, cloth simulation,
or foot-locked animation correction. A forearm-pose check confirmed both generated
arm surfaces deform with their original rigs; this is not a full motion QA pass.

Rigged assets were saved at the origin. Showcase placement is stored separately
in the animation project. Edit generated objects directly for further modeling;
rerunning the builder from scratch creates fresh geometry.
