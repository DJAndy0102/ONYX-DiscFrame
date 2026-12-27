# QC Rubric

## Per-shot acceptance (all must pass)

- **Identity**: same face, hair, wardrobe, proportions, asymmetries (slit
  side, hair side, prop hand) as the anchor. Any drift = fail.
- **Space**: only objects belonging to this space; forbidden-objects list
  absent. Space fusion = automatic fail, regenerate.
- **Geography**: screen direction and axis side match the plan; entry/exit
  sides connect to neighbours; landmarks not mirrored.
- **Action**: the one main action completes; no extra actions, no frozen or
  looping limbs; hands/props intact.
- **Camera**: the declared move only, smooth, motivated, start/end frames
  composed; no drift/spin/through-object moves.
- **Light/color**: key direction and palette match the scene design; face
  readable; no exposure pumping.
- **Audio**: bed continuous unless silence is planned, effects match materials/actions, dialogue
  wording verified by listening or transcription (else label unverified).
- **Technical**: duration, aspect, resolution as declared; no generated
  subtitles/watermarks/text artifacts.

## Whole-film acceptance

- Story reads without explanation: goal, obstacle/arrival, emotional beat,
  ending frame. With scene cards, give a timecode for every must-keep event.
  Unwatched or unheard scenes stay `NEEDS_REVIEW` (`narrative-montage.md` §5).
- Geography is learnable: viewer can say where each space is relative to the
  others; no teleporting, no direction flips.
- Continuity ledger clean: wardrobe, props, time of day, selected takes.
- Sound: loudness even, dialogue intelligible, bed never fights speech,
  J/L-cuts land where designed.
- Honesty label attached: native resolution, dialogue verification status,
  degradation level (film / silent / animatic / paper).

## Retry ladder (max 3 generation attempts total per shot, including initial)

1. Same prompt, new seed.
2. Change exactly one variable: shorten action, lock camera, strengthen
   reference binding, simplify background.
3. Split into two shots, or route around with insert/cutaway/reaction.
4. Still frame + slow push-in, for a preview only. The film motion gate
   rejects it.

These are alternatives, not four additional attempts. The three attempts
are shared by every engine tried. Split shots do not reset the original
shot budget. Use fallback only within authorized remaining
resources.

Log every failure class in QC_LOG.md; recurring classes become explicit QC
checks for later shots. Budget gate: stop and report at 80% of ceiling.

## Quantitative acceptance thresholds (current)

Score each applicable dimension 0–5 (agent/human inspection, or host-wired
vision tool; `scripts/qc_score.py` computes the verdict). A shot passes only
if every hard-fail dimension is at maximum requirement, every dimension meets
its minimum, and the weighted mean is ≥ 4.5.

| Dimension | Weight | Minimum | Notes |
|---|---|---|---|
| space_fusion_free | 3 | 5 (hard fail) | any foreign object = reject |
| identity_consistency | 3 | 4 | face/wardrobe/proportions vs registry assets |
| axis_direction | 2 | 5 (hard fail) | direction flips reject |
| background_consistency | 1 | 3 | room layout vs scene plate |
| temporal_flicker_free | 1 | 3 | VBench-style flicker check |
| motion_smoothness | 1 | 3 | no warping/teleporting limbs |
| prompt_adherence | 2 | 4 | action, beats, bindings realized |
| aesthetic_quality | 1 | 3 | composition/light per references |
| dialogue_verbatim | 2 | 5 (hard fail) | only when dialogue exists; transcribe and compare |
| audio_sync | 1 | 4 | lip/effects sync; only when audio exists |

Whole-film acceptance: all shots pass; ledger reconciled (no unexplained
state change); loudness/music bed continuous across cuts; grade consistent
(no extension-handover color steps); provenance record complete; rights gate
cleared for the intended use. Report pass rate and mean scores with the
delivery — measured, never estimated.

## V1 strict score sheet

Generate with `qc_score.py SHOTLIST.json --template`. Fill every dimension
with a finite number in 0–5 after inspecting the actual media. Only
`dialogue_verbatim` and `audio_sync` can be null: provide
`context.has_dialogue=false` or `context.has_audio=false` respectively,
plus a non-empty `na_reasons` entry keyed by the dimension. Silent audio
requires explicit suppression of speech/effects/ambience/music in the plan.
A missing plan is not evidence of silence. Never mark actual audio or dialogue
N/A. Other dimensions are mandatory (evaluate even a still/empty scene
against its intended composition and behavior).
For delivery, `qc_score.py SCORES.json --shotlist SHOTLIST.json` checks the
complete expected shot set and N/A context. Duplicate or empty shot IDs,
empty sheets, missing scores, and invalid numbers reject. The script does not
verify the truth of human/agent ratings; retain inspection evidence in QC_LOG.

Use the unrounded mean over applicable weights. The full and visual-only
minimum profiles score 71/17 and 57/14. Both fail the independent 4.5 gate.
A dimension established as absent must be N/A even if a numeric score would
improve the mean. Whitespace-only dialogue counts as absent. A sound-effects
shot still requires audio_sync. Validate the plan before scoring.
