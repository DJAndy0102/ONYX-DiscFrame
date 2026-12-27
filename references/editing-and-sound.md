# Editing and Sound

## Cutting

- Cut on action or emotion. Cut mid-gesture only when the next shot repeats
  the movement. Record the reason in `cut_reason`: new space, new information,
  reaction, time skip, insert.
- **Match cut**: composition/action/sound bridges two shots.
- **Insert/cutaway**: cover omitted travel, hard actions, or dialogue edits.
- **J-cut**: next scene's sound starts before the picture (restaurant murmur
  leaking into the corridor). **L-cut**: current sound continues over the next
  picture. Both glue space transitions better than dissolves.
- Hard actions (sitting, turning, embracing, handing objects) prefer the
  cutaway cheat: start the action → cut to insert/reaction → action complete.

## Sound layers (design separately, mix last)

1. **Bed**: ambience continuous across cuts; music may stop on purpose.
   One ambience per space; crossfade at thresholds.
2. **Effects**: per-shot, material-specific. Footsteps change with floor
   (marble bright, carpet muffled); elevator chime, chair scrape, glass,
   fabric. Effects sell geography as much as picture does.
3. **Dialogue**: one short line per shot; record/generate separately when the
   video model can't do the language reliably, then lay over a reaction or
   over-the-shoulder shot. Verify wording by listening/transcription before
   claiming the line is exact.

Normalize loudness across the film; keep dialogue intelligible over the bed
(duck music under speech). Leave a beat of near-silence where the story
breathes (e.g. final waiting shot).

## Subtitles

Post-production only, never generated into the picture. Place inside safe
areas (above platform UI), one line at a time, timed to dialogue. Burn-in
only when the delivery target requires it; otherwise sidecar file.

## Bundled assembler (V1)

The manifest may specify separate timed `audio_tracks` with role, path,
linear gain, and start_s. Keep clip audio by default; use original_gain=0
only if intentionally replacing it. Short beds are padded with silence and
do not cut picture duration. Output is a mixed AAC track, not separate stems.
For precise ducking, crossfades, integrated loudness targets and J/L-cut
trims, prepare the stems with an editor; these are not automatic here.

Re-encoding follows the first clip's displayed orientation, including
quarter-turn metadata. Frame rate falls back from average to nominal to
30 fps. Rates outside (0, 120] are ignored. When audio is present, the
output must expose its own positive stream duration within 0.25 seconds
of picture duration. For a short native track, re-encode to pad it.

Stream copy requires equal rotation angles modulo 360, even for clips with
the same encoded dimensions. Use --reencode for mixed orientations. Missing
or malformed rotation metadata defaults to zero. Inspect the resulting
orientation manually if the input metadata is unreliable.
