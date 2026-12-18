# Asset records

Large models live in `/mnt/HDD/Animation Workflow/Asset Library`.
`library.json` sets the default destination for new generated assets.
Existing records contain the explicit file locations on that HDD.

- `characters/<name>/character.json` stores the Blender model location, skeleton,
  character settings and related parts. `character.png` is the preview.
- `parts/<name>/part.json` stores a component model location, default settings
  and fitting presets. `part.png` is the preview. Reference pictures are also
  represented as parts with an image file location.
- `actions/<name>/` contains animation metadata pointing to HDD FBX clips.

Edit the assembled female in the HDD file referenced by
[hunyuan_female/character.json](characters/hunyuan_female/character.json).
The earlier single-mesh version remains under `hunyuan_female_original` for
Animation 1 and for the original GLB rigging batch.

Animation 2 links the assembled collection and uses a local rig override.
Its `metadata/references/assets.json` points to the character record. The
record lists the individual part records and their presets. See the
[editing instructions](../scripts/README.md#editing-a-library-character).
