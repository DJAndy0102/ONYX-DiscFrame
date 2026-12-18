# AI Cinema Production Workflow: Prompts, Keyframes & Drift Control

Use these recipes only within the access, rights, retry and cost gates in SKILL.md. Provider support must be verified per model.
> **Maps to**: `SKILL.md` (Stages 1–7), `shotlist.schema.json`, `asset-registry.schema.json`.

---

## 1. The Golden Production Loop (Still-First + Keyframe-Locked)

Never generate raw Text-to-Video (T2V) for multi-shot narrative films unless exploring loose B-roll. Top creators follow a strict 5-step loop:

1. **Asset Lock (Character + Space + Prop Sheets)**:
   - Generate multi-angle character sheets (front, 3/4, profile, back + neutral lighting), empty scene plates (master + reverse angle), and hero prop stills.
   - Register each approved file in `asset-registry.json` with a stable ID (`char_lin`, `loc_taipei_alley`, `prop_umbrella`).
2. **Hero Keyframe Generation (Image-First Gate)**:
   - Prefer approved opening frames. Generate missing frames only when authorized.
   - If approved and affordable, compare two candidates on critical shots for identity, blocking and lighting. Otherwise use one approved frame. Record the selection.
   - Apply color-grade consistency **to the keyframe stills before I2V** so every video clip inherits the same look.
3. **First-to-Last Keyframe Control (Start + End Anchoring)**:
   - Whenever the target video model supports **First + Last Frame** (e.g., Kling, Seedance, Veo, MiniMax H3, Wan I2V):
     - Generate both `start_frame.png` and `end_frame.png` from the same character/scene references.
     - Keep spatial displacement physically plausible for the clip duration (3–5s).
     - Use the video prompt strictly to describe the **transition path, timing, and physics** between Start and End — never re-describe static appearance that is already visible in the frames!
4. **Shot-Level Generation + Atomic Retry Ladder**:
   - Maximum **3 attempts per shot including the initial attempt**, subject to stricter user caps. Stop at the budget gate.
   - Retry 1: New seed, same prompt.
   - Retry 2: Simplify motion (remove secondary action or slow camera move).
   - Once exhausted, use already approved material or report the gap. Splitting a shot never resets the cap.
5. **Post-Production Glue**:
   - Prepare overlapping dialogue and ambience in the host editor. Mix timed stems with scripts/assemble.py. Listen across each cut.

---

## 2. Two Prompt Blueprints (T2I Keyframe vs. I2V Motion)

### A. Keyframe Image Prompt (T2I / Multi-Ref) — Describe Everything Visible
Use the 6-slot formula (in exact priority order):
```text
[1. Shot Size + Lens + Angle] +
[2. Character Identity Lock + Pose + Micro-Expression] +
[3. Playable Action / Prop Interaction] +
[4. Space Landmarks + FG/MG/BG Depth Layers] +
[5. Motivated Key/Rim Lighting + Color Temp + Material Texture] +
[6. Film Stock / Optical Grain / Aspect Feel]
```
- **Positive-only visual phrasing**: Describe what *is* in frame (`"empty rain-slicked concrete alley"` instead of `"no cars, no people"` — many models render negated nouns).
- **Zero production meta-text**: Never write `"Shot 3"`, `"180-degree rule"`, or `"4K masterpiece award-winning"` inside prompts.

### B. Image-to-Video Motion Prompt (I2V / First+Last Frame) — Motion & Sound Only
When feeding an approved `start_frame.png` into an I2V model, **strip static appearance descriptions** (repeating clothes/background causes texture shimmering and identity drift):
```text
[1. Subject Motion + Timing Beats (0-2s / 2-5s)] +
[2. Secondary Physics (hair, coat hem, rain droplets, steam, reflections)] +
[3. Camera Movement + Speed + Stabilization] +
[4. Explicit Audio / Dialogue / Sound Suppression]
```
Example (Rainy Taipei Night, 5s I2V):
> *0–2s: The woman slowly lowers her clear umbrella to shoulder height, raindrops rolling off the plastic rim; her eyes shift from the wet pavement up toward the warm noodle-shop doorway. 2–5s: She takes two measured steps forward as steam drifts across the warm doorway light. Camera executes a steady, slow push-in on a 35mm lens with subtle handheld breathing. Audio: steady rain on umbrella and asphalt, distant scooter hum, soft noodle-shop ambient warmth; no music, no dialogue.*

---

## 3. Route each shot by capability

Use scripts/director.py with the options in [contracts](../docs/contracts.md).
Preserve the composition and emotional beat on every device.

- Without a renderer deliver the board and shot instructions. Add geometric timing when FFmpeg is available.
- For a graphic insert, prefer approved local artwork and an available host compositor. Mix original audio locally.
- For performance, verify the local workflow with one sample. No GPU threshold implies readiness.
- If motion requires a remote provider, disclose the proposed transmission and quote. Wait for permission. No automatic paid fallback.

## 4. Common AI Failure Modes & Immediate Fixes

| Failure Mode | Symptom | Root Cause | Immediate Fix |
|---|---|---|---|
| **Identity Drift** | Face/wardrobe mutates mid-shot or across cuts | Re-prompted static traits in I2V, or switched aspect ratio / ref set | Lock identical `asset_refs` & aspect ratio; use approved keyframe I2V with motion-only prompt. |
| **Space Fusion** | Wrong room's furniture bleeds into frame | Prompt mentions off-screen space or omits `forbidden_objects` | Run `validate_shotlist.py`; describe only visible landmarks of current `space`. |
| **Rubber Physics / Morphing Hands** | Fingers fuse, props melt during interaction | Too many actions packed into 5s clip | Cut to 1 simple beat; use First+Last Frame anchoring or cutaway cheat. |
| **Audio Hallucination** | Random chatter or cheesy stock music appears | Unwritten `sound_design` on native-audio models | Explicitly write `no music, no dialogue` or exact 4-layer sound cues in every shot. |
