# Pre-Flight Reality Grounding Gate

When a user prompt names a **real-world anchor** (a specific city, district, landmark, historical era, cultural streetscape, or real commercial brand/product — e.g. "Taipei", "Dadaocheng", "Kyoto"), AI image and video models frequently suffer from **cross-region drift** (mixing Japanese kanji/kana, Hong Kong trams, or Simplified Chinese into a Taipei street).

## When to trigger

- **Trigger** ONLY when the brief names a real-world place, era, or commercial product.
- **Skip silently** for purely fictional, sci-fi, fantasy, or abstract worlds.

## Single-turn bounded clarification (1 question, 3 choices)

Before locking the scene geography or generating stills, ask ONE concise 3-way choice:

1. **Real-World Grounded (`real_grounded`)**: Run external reference indexing first (web/image/maps search or user-supplied photos) to lock authentic architectural, signage, vehicle, and lighting details before rolling cameras.
2. **Vibe-Inspired (`vibe_inspired`)**: Capture the mood, color temperature, and atmosphere without requiring exact landmark fidelity (fastest).
3. **Stylized / Fictional (`stylized`)**: Freely adapt elements without real-world constraints.

## Mandatory external indexing & offline fail-safe

If the user chooses **`real_grounded`**:
1. Use the host agent's authorized search/image tools (or user-provided reference photos) to populate the optional grounding fields in `geography.json` (`schemas/geography.schema.json`):
   - `grounding_mode`: `"real_grounded"`
   - `real_world_anchor`: exact named place/subject
   - `verified_visual_anchors`: concrete real features that MUST appear (e.g. Taipei covered arcades / 騎樓, Traditional Chinese vertical/horizontal signs, yellow taxis, wet asphalt)
   - `forbidden_drift`: cross-region elements explicitly banned from prompts and QC (e.g. Japanese kana signs, Simplified Chinese, Hong Kong double-decker trams)
   - `grounding_sources`: verified source records or registered local reference photo asset IDs
2. **Offline Fail-Safe**: If the host environment has NO external search/image tools and the user provided NO reference photos, **do NOT hallucinate landmarks or fake citations**. Inform the user clearly and ask them either to supply a reference image or confirm downgrading to `vibe_inspired` (recorded in `DECISIONS.md`).
