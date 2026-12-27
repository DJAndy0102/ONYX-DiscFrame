# Directing Performance, Micro-Emotion, Editing & Narrative Rhythm

> **Module Role**: Playable physical acting, micro-expression control, shot-length pacing curves, and audio-driven editing for AI cinema.
> **Maps to**: `shotlist.schema.json` (`action`, `timed_beats`, `duration_s`, `cut_reason`, `dialogue`, `sound_design`).
> **Core Principle**: AI models cannot act abstract adjectives (`"she feels deeply betrayed"`). Direct **observable physical behavior** (`"her eyes drop to the envelope, jaw tightens, hand stops mid-air before pulling back"`).

---

## 1. Playable Action Translation (Adjective -> Physical Beat)

Replace internal emotions with **visible micro-actions** + **timing**:

| Abstract Emotion (Avoid) | Playable Physical Direction (Use in Prompts) | Recommended Shot Size |
|---|---|---|
| **Hesitation / Doubt** | Hand pauses 1 second above door handle; shallow exhale; eyes dart left before returning to target | MCU / CU |
| **Quiet Grief** | Shoulders sink slightly; prolonged unblinking stare downward; slow swallow; still posture | CU / ECU |
| **Suppressed Anger** | Jaw clenches; fingers grip cup tightly; voice stays low and measured; eyes locked without blinking | MCU / OTS |
| **Sudden Realization** | Subtle head tilt; eyes widen slightly; breath catches; body freezes mid-stride | CU |
| **Warm Relief** | Tension drops from brow; small asymmetrical smile; slow exhale; shoulders relax | MCU |

### Action Complexity Cap per Clip
- **3–5s clip**: Maximum **1 primary physical beat** (e.g., *turns head toward window and sets cup down*).
- **6–8s clip**: Maximum **2 sequential beats** separated by a clear pause (`0–3s: reads note; 3–6s: folds note and looks up`).
- **Hard-to-generate actions** (sitting down from standing, 180° full-body turn, intricate hand-to-hand object handoff, hugging): **Always use the Cutaway Cheat** — Shot A shows intent (*hand grips chair back*), cut to Shot B already in stable end pose (*seated, leaning forward*).

---

## 2. Micro-Expression & Dialogue Lip-Sync Discipline

1. **One short line per shot** (ideally 4–12 spoken words / 2–4 seconds), leaving **0.5s breathing room before speech** and **0.5–1.0s reaction hold after speech**.
2. **Never pack two speakers' back-and-forth into one AI shot** — cut to reaction shot (`L-cut` or `J-cut`) so the non-speaking character's face doesn't hallucinate phantom mouth movement.
3. **Silent Listening Beats**: A 2–3s silent reaction close-up often carries more cinematic weight than dialogue and has 3× higher AI generation success rate.

---

## 3. Narrative Rhythm & Shot-Length Pacing Curves

Control viewer emotion by **varying shot duration (`duration_s`)** intentionally instead of making every shot 5.0s:

| Scene Archetype | Pacing Curve (Seconds per Shot) | Editing Grammar |
|---|---|---|
| **Atmospheric Drama (e.g., Rainy Taipei Night)** | `6s (WS) -> 4s (MS) -> 5s (MCU) -> 3s (Insert) -> 6s (CU hold)` | Slow breathing rhythm; linger on faces and rain ambience; use J-cuts to introduce interior sound before visual cut. |
| **Commercial Product Ad (15–30s)** | `1.8s (Hook) -> 2.2s (Problem) -> 2.5s (Hero Reveal) -> 1.5s (Detail) -> 1.5s (Detail) -> 3.0s (End-card)` | Front-load visual hook in first 2 seconds; cut on music transient / percussion beat; crisp match-cuts on motion. |
| **Suspense / Twist Short (30–60s)** | `5s -> 4s -> 3s -> 2s -> 1.5s -> [0.5s silence] -> 4s (Twist Reveal)` | Progressive compression (accelerating cuts) leading to a dead-stop hold on the twist frame. |

---

## 4. Cut Motivation & Audio-Driven Transitions

Why a cut exists is decided in `narrative-montage.md`; write that reason in `cut_reason`. The entries below are ways to carry it out, not a closed list of reasons:
1. **Action Match-Cut**: When both shots contain the same movement, cut mid-motion (door begins opening in WS -> completes opening in MS) to hide seam and maintain momentum.
2. **Eyeline / Reveal Cut**: Character looks off-screen -> cut to what they see (POV or object insert).
3. **Emotional Escalation**: Step closer (`MS -> MCU -> CU`) only when stakes or intimacy increase.
4. **Spatial Threshold**: Crossing spaces always cuts (`leave -> threshold -> establishing`).
5. **J-Cut (Audio Leads Video)**: Next scene's ambience or first spoken word enters 0.5–1.5s *before* the picture cuts — strongest tool to glue disparate AI clips into one cohesive film.
6. **L-Cut (Video Leads Audio)**: Current speaker's voice continues over the listener's reaction shot — hides lip-sync imperfections and deepens drama.

---

## 5. Director's Rhythm Audit Checklist
- [ ] Are shot durations varied to match tension, rather than uniform 5s blocks?
- [ ] Is every emotional state written as a concrete, visible physical beat?
- [ ] Are complex full-body transitions split with cutaway cheats?
- [ ] Does every scene transition state how sound crosses it (J-cut, L-cut, bed, or deliberate silence)? J/L-cuts need an editor; the bundled assembler does not make them.
