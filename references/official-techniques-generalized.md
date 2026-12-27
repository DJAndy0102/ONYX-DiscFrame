# Official Techniques, Generalized (vendor-neutral core)

Techniques absorbed from official vendor guidance — chiefly Meta's Muse
Video 2 / Muse Image 2 agent skills and API docs (verified 2026-12-17; see
`docs/sources-and-licenses.md`) — rewritten as portable directing method.
Vendor syntax (`@Image1`, parameter names, size tables, pricing) is isolated
in `references/tool-adapters.md`; nothing here requires a specific model.

Evidence note: official *capability* claims (consistency, seamless extension,
rankings) are vendor claims, not independently verified by this package.
Officially admitted limits are treated as reliable and built into the rules.

## 1. Still-first gate

Approve cheap stills before spending video seconds: character sheet, scene
plates, first frames, storyboard frames. Rationale: image generation is
typically ~10× cheaper per unit than video seconds (snapshot: Muse Image 2
US$0.01/image vs Muse Video 2 US$0.08/second, 2026-12-17), and a wrong face
or room caught in a still costs one image, not a clip plus retries.
Gate rule: no shot enters video generation until its character anchor, scene
plate, and first-frame composition are approved or explicitly waived in
DECISIONS.md.

## 2. Numbered reference-asset registry and binding

Maintain a registry of reference assets with stable IDs and one job each:
`char_lead_sheet`, `char_lead_face`, `scene_dining_plate`, `prop_folio`,
`voice_lead_sample`. Rules generalized from official binding guidance:

- One asset, one responsibility (face / wardrobe / room / prop / pose / style
  are separate assets, not one overloaded image).
- First mention binds name to asset ("Elena [char_lead_sheet] holds the
  folio [prop_folio]"); afterwards refer by name only.
- Scene assets bind the whole space ("the entire scene takes place inside
  [scene_dining_plate]").
- Keep the same asset set and aspect ratio across a sequence; swapping either
  mid-sequence forces reinterpretation and drift.
- Re-bind character assets on every extension/continuation request; do not
  assume the model remembers.
- Voice samples: 10–12 s, clean, single speaker; do not add timbre adjectives
  in the prompt — models follow the text over the sample.
- Editing vs continuing are different intents; state which ("edit this clip,
  do not continue it" vs "continue from the previous clip").
- References keep a character consistent *but not always exactly* (official
  wording). Registry binding reduces drift; QC still decides.

Adapter mapping: Muse `@Image1/@Video1/@Audio1`, Veo ingredients, Kling
elements, Seedance reference tags, Runway first-frame, local IP-Adapter-class
nodes — all are renderings of the same registry.

## 3. Timed beats

Structure any shot longer than a single action as timed beats:
`0–3s … (camera note)`, `3–7s …`, each beat one action with its camera move.
Dialogue in the form the target tool takes (usually quotes, see
`prompt-templates.md`), speaker named, each line written once. On-screen text
spelled verbatim. One continuous take is requested explicitly when wanted.
Validator checks beats are ordered, non-overlapping, inside the shot
duration, and each ≤10 s (warning above ≈10 s: quality sweet spot).

## 4. ≈10-second beat + extension chain

Official guidance converges across vendors: ~10 s is the quality/instruction
sweet spot; longer single generations degrade in the back half. Plan long
scenes as ≈10 s beats joined by cuts (preferred, preserves geography) or by
an extension chain (continue from previous clip's last frame). Extension
costs, officially admitted: each handover dulls audio and shifts color, and
music tempo/melody may not continue. Therefore: fewer, longer extensions;
re-lay music/ambience as a continuous bed in post; re-bind character assets
each hop; cap chain length in the shotlist (`extension_chain` field,
validator warns beyond 3 hops). Note: two conflicting official-guidance
summaries exist for Muse long-form strategy (20–30 s opener + 8–10 s
extensions vs ~10 s segments); treat as unverified, test one chain before
committing a film to it.

## 5. Explicit sound design and suppression

Native-audio models invent speech/music if sound is unwritten. Every shot
declares: dialogue (or none), effects, ambience, music — or explicit
suppression (`no speech` / `no music` in adapter syntax; these negative
forms are the documented exception to "describe what you want"). Sound
continuity across clips is not guaranteed; the continuous bed is laid in
post, per-shot generated audio is treated as effects/dialogue stems.

## 6. 3D blockout / previs specification

For complex staging, author structure before surface: a rough 3D blockout
(grey boxes/capsules, e.g. Blender playblast) fixing positions, occlusion,
camera path, focal length, and timing; prompt + reference assets fix
appearance and sound. Portable spec per shot: subject start/end positions in
floor-plan coordinates, camera start/end, path type (locked/push/track/arc),
speed curve (ease in/out, stop point), focal length, duration. Degradation:
models accepting reference video get the playblast; others get first/last
frames rendered from the blockout; text-only models get the spec translated
to camera language. Input-format details for vendor 3D-previs features were
not publicly documented as of 2026-12-17 — verify per adapter.

## 7. Multi-keyframe storyboard sheet

The storyboard is an executable constraint, not a mood board: per shot, list
keyframe stills with timestamps (first frame, beat boundaries, last frame).
Adapters render this as: native multi-keyframe input where offered (snapshot:
Luma up to 64 frames, Kling up to 10, Pika 2–5), first+last frame where that
is the limit, or reference stills + timed beats where neither exists.

## 8. VBench-style QC dimensions

Borrow the dimension set of open video-generation benchmarks (VBench /
VBench-2.0) for per-shot QC: subject consistency, background consistency,
temporal flicker, motion smoothness, dynamic degree, aesthetic quality,
imaging quality, prompt/object/scene adherence, plus this skill's directing
dimensions (space fusion, axis/direction, entry/exit, dialogue verbatim,
audio sync). `references/qc-rubric.md` gives quantitative thresholds;
`scripts/qc_score.py` generates the score sheet. Automated pixel scoring is
not bundled — dimensions are applied by the agent/human inspecting frames
unless the host wires a vision model or benchmark tool.

## 9. Rights, consent, and provenance gate

- **Commercial terms gate:** before commercial delivery, read the chosen
  model's current terms and record version/date. As of 2026-12-17, no public
  explicit commercial-use grant, rights-ownership statement, or IP
  indemnification was found for Muse Video/Image outputs; marketing to
  creators/small businesses is not a license. Default assumption:
  *commercial use unconfirmed* until terms say otherwise. Where certain
  rights are required, prefer models with explicit terms (e.g. Apache-2.0
  local models) — still verify.
- **Consent gate:** real-person likeness/voice requires documented consent
  before generation; vendor celebrity/public-figure blocks are not a
  substitute.
- **Provenance:** record model, version, date, prompt, and asset IDs per
  shot. Platform watermarks (e.g. Meta Content Seal, Google SynthID/C2PA)
  are not interoperable; if standard provenance is required, sign a C2PA
  manifest in post rather than assuming a platform watermark verifies
  externally.
- **Data retention:** some APIs retain inputs/outputs and offer no zero-data
  retention (Muse Video 2 snapshot: outputs kept 30 days, no ZDR). Flag
  confidential material before routing.

## 10. Prompt anti-patterns (officially documented)

- Production notes in prompt ("add title card later") get generated in-frame.
- Naming exclusions makes them appear — describe what should be present
  (sound suppression is the exception).
- Timbre adjectives alongside a voice sample override the sample.
- Camera move mismatched to action (static camera for a chase).
- Contradictory reference assets; mid-sequence aspect-ratio or asset swaps.
- Extension without re-binding character assets.
