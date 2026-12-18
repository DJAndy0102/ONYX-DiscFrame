# Character Consistency

## Identity block

One verbatim text block per character: face, hair, wardrobe, proportions,
signature items. It is copied character-for-character into every shot prompt
and stored in `identity_blocks` in the shotlist; the validator rejects drift.
Identity (static) and motion (action/camera) are separate prompt parts —
never rewrite identity to describe an action.

Example: "same photorealistic woman, long dark wavy hair, burgundy satin
floor-length gown with high slit, red stiletto heels, slim build".

## Reference set (generate once, reuse everywhere)

- **Anchor**: front, full body, neutral background, neutral expression.
  Every other view derives from the anchor, not from text alone.
- **Three-quarter** and **profile** views, same wardrobe and lighting family.
- **Expression sheet**: neutral, soft smile, waiting, surprised, angry —
  same face, only expression changes.
- **Wardrobe/proportion notes**: slit side, hair side, heel color, jewelry,
  head-to-body ratio, height relative to doorways/tables. Asymmetries are
  continuity traps; write them down and check them in QC.
- **Scene plates**: empty version of each space, so background geography is
  bound the same way the character is.

## Binding per model family

Reference-image ingredients / character reference / first-frame anchoring /
element binding — the mechanism differs, the rule doesn't: same references,
same identity block, every shot. If a model supports only first-frame image
input, generate each shot's first frame as a still, QC it, then animate with
a motion-only prompt.

## Continuity ledger

Per project, track in `state.json`/QC log: wardrobe state, hair state, props
in hand (which hand), injuries/makeup changes, time of day, and which take
was selected per shot. A prop that switches hands or a slit that switches
legs is a QC failure, same class as a face change.

## Multi-character scenes

One identity block and reference set per character; name them consistently
(`lead`, `host`, `waiter`). Keep characters distinguishable by silhouette and
wardrobe color so the model doesn't merge them. Two-shots obey the axis:
each character keeps their screen side for the whole scene.
