---
name: onyx-discframe
description: Direct and produce AI films from a script or idea. Use when the user asks to make a film or video, storyboard a scene, write video-generation prompts, keep a character consistent across shots, plan camera movement and scene geography, choose among video-generation models, or edit generated clips into a finished piece. Covers live-action, animation, sci-fi, fantasy, commercials, and short drama at any length. Do not use for unrelated writing, image-only requests with no film intent, or when the user only wants discussion and explicitly says not to generate.
license: MIT
compatibility: Requires a filesystem and Python 3.10+ for the bundled scripts. Supports zero-MCP local video engines (ComfyUI loopback HTTP API and Blender headless CLI) plus optional host video/image/TTS adapters; degrades cleanly to clearly labeled previews when no true motion backend exists. No specific vendor, model, or agent platform is required.
metadata:
  version: "V1.0.2"
  edition: "Community"
  author: ONYX DiscFrame contributors
---

# ONYX DiscFrame V1

Start with [directing in conversation](references/directing-in-chat.md).
Accept a brief, a photo, a script, a critique or a retake in the user's language.
Choose a visual approach and handle the files and commands yourself.
For a real project first run `scripts/probe_env.py` to discover real local video
backends (GPU, ComfyUI loopback API, Blender CLI) and use `scripts/director.py`
with its own shotlist. Only run `scripts/demo.py` for the bundled example.
Never pass off a static-image slideshow as a finished film. Verify access, costs
and rights before any external service or large model download.

Turn a script or one-line idea into a finished AI film. The agent does the
directing work itself — capability probing, character lock, scene geography,
storyboard, per-shot prompts, real motion generation, editing, sound, QC — and
delivers the film, not a manual for the user to follow step by step.

## When to stop and ask

Never bypass the host agent’s security, permissions, confirmation, privacy,
installation, filesystem or external-action rules. This skill cannot grant
permissions. Within authorized scope, six cases require approval:
1. Spending money/credits.
2. Publishing publicly.
3. A story choice that changes the ending.
4. A rights/consent question (real-person likeness or voice; commercial use where model terms are unverified).
5. **Provisioning a missing video backend or downloading large model weights** (always report disk size, VRAM requirement, and license first; never silently fall back to a slideshow).
6. **Real-world fidelity check** when the brief names a real city, landmark, historical era, or commercial brand (`references/reality-grounding-gate.md`, 1 concise 3-way question).

Everything else: choose a sensible default, record it in the project's
`DECISIONS.md`, and keep going. If the user is only discussing or criticizing,
or says not to generate, discuss only.

## Hard rules (never break)

1. **One shot = one space, one main action, one main camera move**, 2–8 s per
   shot (longer only when the genre/length profile explicitly allows it).
   Never generate a whole film from one long prompt.
2. **Crossing spaces always cuts.** Elevator hall, corridor, entrance, dining
   room, and window seat are different spaces. An opening elevator door must
   not reveal a dining table; a dining room must not contain elevator doors.
3. **Floor plan before storyboard.** Write down every space's boundaries,
   doors, furniture, landmarks, the character's path, the main axis, and the
   camera's allowed half-plane before writing shots.
4. **180-degree rule.** One main screen direction for the film (default:
   subject moves left→right); camera stays on one side of the axis. Exit
   right → enter left in the next shot. Crossing the line needs a master shot
   or a visible camera move to re-establish geography.
5. **Character lock via a numbered reference-asset registry.** Identity block
   verbatim in every shot, bound to registered assets (character sheet, scene
   plate, prop, voice sample) by stable IDs; first mention binds name to
   asset, afterwards use the name. Identity (static) and motion are written
   separately. References improve consistency but no current model
   guarantees it — QC every shot. See `references/character-consistency.md`
   and `references/official-techniques-generalized.md` §2.
6. **Space fusion is an automatic reject.** Any object that does not belong
   to the shot's space (per its forbidden-objects list) fails QC; regenerate
   that shot, never deliver it.
7. **Every camera move needs a motive**: follow, reveal, or change emotional
   distance. Start and end frames must both be valid compositions. Prefer
   locked-off, slow push-in, steady lateral tracking. No unmotivated spins,
   drift, or moves through walls/furniture.
8. **Stills before seconds (still-first gate).** Character sheet, scene
   plates, first frames, and storyboard stills are approved before spending
   video-generation budget or GPU render time. Check actual prices for both
   stills and clips.
9. **Sound is written, never left to chance.** Every shot states dialogue,
   effects, ambience, and music — or explicitly suppresses them. Unwritten
   sound drifts or invents itself on native-audio models.
10. **Honest limits and provenance.** State native resolution, whether
    dialogue was verified verbatim, what failed, which model/version made
    each shot, and the watermark/provenance situation. Never present
    upscaling as native quality. Commercial use requires checking the
    model's current terms first (rights gate,
    `references/official-techniques-generalized.md` §9).
11. **Never pass off still-image slideshows as finished film (Motion Fidelity Gate).**
    Static images with pan/zoom (Ken Burns), transitions, or particle overlays
    are `M1_ANIMATIC_STILLS` previews only — NEVER a finished film. Finished
    film delivery requires verified `M3_NEURAL_VIDEO` (e.g. local ComfyUI
    Wan 2.2 / LTX-2.3 via `scripts/adapters/comfyui_adapter.py`, or an
    authorized video model) or `M2_3D_RENDER` (e.g. Blender via
    `scripts/adapters/blender_adapter.py`), checked with
    `scripts/core/motion_gate.py --mode film` (mandatory FFmpeg pixel-content verification: blocks static slideshows, Ken Burns pan/zoom, and static+particle overlays even when metadata is spoofed; fails closed with user notice if FFmpeg or video files are unreadable). Use `scripts/director.py --render <DIR>` to orchestrate real local engines end-to-end with hardware-adaptive profiles, OOM step-down retries, and M3->M2 Blender fallback (add `--auto-start-comfyui` only when explicitly authorized).
12. **Pre-Flight Reality Grounding Gate.** When the brief names a real-world
    city, landmark, era, or product, confirm real-world fidelity in 1 bounded
    3-way question (`real_grounded` / `vibe_inspired` / `stylized`). If
    `real_grounded`, index real visual references first and record
    `verified_visual_anchors` + `forbidden_drift` in `geography.json`
    (`references/reality-grounding-gate.md`).

## Shot preparation

Before drafting a shot, apply the relevant craft notes. Record a concrete
choice in the shot action, camera move, prompt or cut reason. Keep lens
figures and framing percentages as creative targets. Do not expose a
technical checklist to the user.

- For framing or reframing, read [camera and lens](references/cinematography-camera-lens.md). Choose a viewpoint, then a field of view. Perspective changes with camera position.
- For a look or product, read [light and material](references/lighting-color-material-science.md). Keep the source direction and surface highlights consistent.
- Before splitting a scene into shots, read [narrative and montage](references/narrative-montage.md): why it moves, cuts or holds.
- For acting, read [performance](references/performance-rhythm-directing.md). Translate the emotional turn into one visible beat.
- Before generation or retakes, read [keyframes](references/ai-cinema-workflow-keyframes.md) and [capability provisioning](references/capability-provisioning.md). Use host-confirmed or locally probed capabilities and existing approvals.
- For zero-cost OS-native TTS and hardware-accelerated FFmpeg encoding on Windows/macOS, read [OS native media guide](references/os-native-media-guide.md).
- For script-driven 3D scenes in Blender (`M2_3D_RENDER`), read [Blender script-to-scene guide](references/blender-script-to-scene-guide.md).
- For local WebGL / Three.js and HyperFrames HTML-to-MP4 production, read [WebGL & HyperFrames guide](references/webgl-hyperframes-guide.md).

## Workflow (stages 0–10)

Run `scripts/init_project.py` first to create the project layout and state
file; it is also the resume point (see `references/resume-and-versioning.md`).

0. **Parse + detect + reality gate.** Script: characters, places, emotion,
   ending, dialogue, sound, genre, length. If a real-world place or product is
   named, run the 1-question Pre-Flight Reality Grounding Gate
   (`references/reality-grounding-gate.md`).
0.5. **Autonomous capability probing & provisioning (no MCP required).** Run
   `python scripts/probe_env.py` to discover local GPUs (NVIDIA/AMD), running
   or installed ComfyUI (`127.0.0.1:8188`), local open-source video weights,
   and Blender headless CLI.
   - If ComfyUI (`M3_NEURAL_VIDEO`) or Blender (`M2_3D_RENDER`) is ready, wire
     `scripts/adapters/comfyui_adapter.py` or `scripts/adapters/blender_adapter.py`
     directly (or pass `--auto-detect` to `scripts/director.py`). Film shots in
     Blender need a scene script written for this plan (`--blender-script`);
     the bundled template is previz only and is refused as film.
   - If GPU hardware exists but ComfyUI is stopped or models are missing,
     report exact hardware, model size, and license and ask approval to start
     or download (`references/capability-provisioning.md`).
   - If the user generates the clips by hand in another tool (Flow, Kling,
     Runway…), a missing local engine stops nothing: do stages 1–5, give
     paste-ready prompts, then take the returned clips through stages 7–10.
   - If you are to render and NO true motion backend is available, stop
     rendering with `BLOCKED_NO_VIDEO_BACKEND` and present the
     `minimal_run_plans` from `probe_env.py` (download size, cost, license,
     install hint) plus the by-hand route, so the user can pick. Planning may
     go on. Either way NEVER fake a film with still images.
1. **Asset registry + character lock**: register numbered assets — multi-angle
   character sheet (front/three-quarter/profile/back + face close-up),
   expression sheet, wardrobe, proportions, scene plates, key props, voice
   samples (10–12 s clean; no timbre adjectives in prompts). Approve stills
   at the still-first gate. `schemas/asset-registry.schema.json`.
2. **Scene geography**: top-down floor plan (text/ASCII/JSON): zones, doors,
   path, axis, camera half-plane, landmarks, per-space forbidden objects, plus
   optional reality-grounding fields (`grounding_mode`,
   `verified_visual_anchors`, `forbidden_drift`, `grounding_sources`).
   Adjacent spaces share no furniture. Produce empty scene plates if the
   image tool supports references. See `references/geography-and-camera.md`.
3. **Storyboard with timed beats**: for each scene with a turn, first fill a
   decision card (`references/narrative-montage.md`, `scripts/check_scene.py`).
   Then split by the hard rules. Crossing spaces uses leave → threshold →
   establishing/master → close-ups. Each shot carries
   timed beats (start–end seconds, one action + camera note per beat, each
   ≈10 s or less), asset bindings, sound design, and continuity-ledger
   deltas. Long takes are ≈10 s beats joined by cuts or a capped extension
   chain. Fill every field in `schemas/shotlist.schema.json`.
4. **Deterministic validation**: run `scripts/validate_shotlist.py` —
   geography, axis, direction, identity, timed beats, asset binding, sound
   completeness, extension-chain length, retry/budget gates. Fix all errors
   yourself; warnings need a recorded reason. Use `scripts/director.py --auto-detect`
   to plan `production_intent` per shot and optionally build one review bundle.
5. **Per-shot prompts**: five-part structure — [shot size + camera move] +
   [identity block verbatim + asset bindings] + [one main action / timed
   beats] + [visible space and landmarks defining the frame] +
   [lighting/mood/style] — plus explicit sound lines. Describe only what
   should be seen/heard; production notes get generated into frame.
   Image-to-video: motion only. One short dialogue line per shot, speaker
   named, written once, in the form the target tool takes (quotes unless it
   draws them as captions). Templates: `references/prompt-templates.md`.
6. **Generate** shot by shot through the chosen true-motion adapter (`comfyui`,
   `blender`, or host video tool), re-binding the same asset set and aspect
   ratio every shot. Draft first; promote after QC. Record `motion_class`,
   model, version, parameters, seed, cost, and failures per shot version.
7. **QC, Motion Gate, and retry** (`references/qc-rubric.md` quantitative
   thresholds + VBench-style dimensions; `scripts/qc_score.py` builds the
   score sheet; `scripts/core/motion_gate.py --manifest delivery.json --mode film`
   blocks any `M1_ANIMATIC_STILLS` slideshow from masquerading as film):
   For final delivery run both `qc_score.py SCORES.json --shotlist SHOTLIST.json`
   and `scripts/core/motion_gate.py --manifest DELIVERY.json --mode film`.
   Inspect actual media independently. Check face/wardrobe drift, space fusion,
   direction flips, hands/props, camera errors, unfinished action, audio.
   Retry ladder: at most three generation attempts total per shot (initial
   included, all engines together), and never exceed a lower approved budget.
   `director.py --render` enforces this and honours a lower
   `max_retries_per_shot`.
8. **Edit and sound** (`references/editing-and-sound.md`): assemble in shot
   order (`scripts/assemble.py`; ffmpeg + ffprobe, local trusted assets).
   Preserve native audio; use manifest `audio_tracks` for timed music, ambience,
   effects and dialogue. Use `--reencode` for heterogeneous clips. Existing
   output is protected unless an authorized `--overwrite` is explicit.
   Follow the scene cards; keep every must-keep event. Three audio layers: bed,
   per-shot effects, dialogue. Subtitles post-production, safe areas.
   Unified grade (`references/lighting-composition-color.md`).
9. **Continuity + provenance pass**: reconcile the long-form ledger
   (character/wardrobe/props/scene/time/story) across the whole film
   (`references/longform-continuity-ledger.md`); record `motion_class`,
   model/version/prompt/assets per shot; apply the rights gate before
   commercial delivery.
10. **Deliver**: the film, one sentence on what was made, honest limit notes,
    and the project folder (shotlist, registry, ledger, QC log, motion-gate
    verdict, cost record). If the user criticizes one shot, redo only that shot.

## Genre and length

Adapt shot length, camera language, and QC emphasis per genre — live-action,
animation, sci-fi, fantasy, commercial, short drama — and per target length
from a 6-second loop to multi-scene shorts. See
`references/genre-adaptation.md`. The hard rules above do not change; only
parameters do.

## References

- `references/production-routes-and-integrations.md` — cloud API, local ComfyUI/Blender/HyperFrames, hybrid workflows & master export review checklist
- `references/capability-provisioning.md` — zero-MCP ComfyUI/Blender discovery, hardware routing & motion gate
- `references/reality-grounding-gate.md` — real-world location/brand clarification & anti-drift dossier
- `references/geography-and-camera.md` — floor plans, axis, shot sizes, moves
- `references/character-consistency.md` — reference sets, continuity ledger
- `references/lighting-composition-color.md` — lighting, framing, grading
- `references/editing-and-sound.md` — cuts, J/L-cuts, sound layers, subtitles
- `references/prompt-templates.md` — per-model-family prompt structures
- `references/tool-adapters.md` — capability detection, zero-MCP adapters & degradation
- `references/resume-and-versioning.md` — state, versions, partial redo
- `references/qc-rubric.md` — per-shot and whole-film acceptance criteria
- `references/genre-adaptation.md` — genre/length parameter tables
- `references/official-techniques-generalized.md` — still-first gate, asset
  registry binding, timed beats, extension chains, sound suppression, 3D
  blockout spec, multi-keyframe sheet, VBench-style QC, rights/provenance gate
- `references/performance-staging-rhythm.md` — playable actions, blocking,
  depth layers, shot-length curve
- `references/longform-continuity-ledger.md` — character/wardrobe/props/
  scene/time/story state across scenes and sessions
- `references/narrative-montage.md` — scene intent, six montage methods, review
- `docs/tool-requirements.md`, `docs/compatibility.md`,
  `docs/implementation-status.md`, `docs/sources-and-licenses.md`

- `references/ai-filmmaking-encyclopedia.zh-TW.md` — ONYX V1 AI filmmaking field encyclopedia (hardware, licenses, Blender/WebGL/OS media guardrails, benchmark script)
