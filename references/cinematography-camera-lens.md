# Cinematography: Camera Placement, Optics, Framing & Motivated Movement

> **Module Role**: Production-grade camera & optical reference for AI Film Directing.
> **Maps to**: `shotlist.schema.json` (`shot_type`, `camera_move`, `axis_side`, `screen_direction`, `prompt`), `geography.schema.json`.
> **Rule**: Never write generic buzzwords like `"cinematic shot"` or `"epic camera"`. Specify **lens focal length + camera height + framing + optical depth + movement motive**.

---

## 1. Focal Length Grammar & Psychological Space

Choose focal length by **narrative relationship**, not aesthetics alone. Keep one consistent lens family per sequence unless a deliberate perspective shift is motivated.

| Focal Length (35mm eq.) | Optical Character | Narrative / Emotional Use | AI Generation Risk & Guardrail |
|---|---|---|---|
| **18–24mm (Ultra-Wide / Wide)** | Strong perspective exaggeration, deep background context, fast apparent lateral speed | Establishing architecture, isolation in vast space, claustrophobic interiors, dynamic chase | Edge distortion warps faces if subject < 1.5m; keep characters in center 60% of frame. |
| **35mm (Classic Narrative Wide)** | Natural human spatial awareness, balanced subject + environment | Master shots, two-shots, walk-and-talk, documentary intimacy, rainy street exteriors | Safest default for multi-character blocking and space continuity. |
| **50mm (Standard / Neutral)** | Zero noticeable perspective distortion, closest to focused human gaze | Objective dialogue, honest emotional beats, clean product demonstrations | Pair with `f/2.0–f/2.8` for natural subject separation without melting set landmarks. |
| **85mm (Portrait / Intimate Tele)** | Gentle facial compression, shallow depth of field, warm bokeh | Close-ups (CU), emotional reveals, dialogue reaction shots, hero product beauty | Always name at least one softly blurred background landmark so the model preserves space continuity. |
| **135–200mm (Long Telephoto)** | Severe Z-axis compression, stacked foreground/background layers, voyeuristic detachment | Surveillance, sniper/stalker POV, crowded street compression (e.g., Taipei night traffic bokeh) | Avoid rapid pans (background smears/hallucinates); use locked-off or slow micro-drift. |

---

## 2. Camera Height, Tilt & Power Dynamics

- **Eye-Level (Neutral)**: Equal footing with character; default for empathetic storytelling.
- **Low Angle (15°–30° up, waist/knee height)**: Confers authority, threat, or heroic scale; emphasizes ceilings, neon overhangs, or sky.
- **High Angle (20°–45° down)**: Vulnerability, entrapment, or tactical overview of floor plan.
- **Dutch / Canted Roll (5°–12° max)**: Psychological destabilization or disorientation. Use sparingly; never leave accidental horizon tilt in neutral shots.
- **Over-the-Shoulder (OTS)**: Anchors dialogue geography. Keep foreground shoulder dark/soft (`15%–25%` frame edge) and **strictly preserve eyeline side** (if A looks screen-right at B, B must look screen-left at A).

---

## 3. Framing, Composition & Negative Space

1. **Headroom & Look Room (Lead Room)**:
   - Give moving or speaking subjects **2/3 open frame in the direction of gaze or travel** (`screen_direction`).
   - Breaking lead room (short-siding the character against the frame edge) creates intentional claustrophobia or impending ambush — record the motive in `cut_reason`.
2. **Three-Plane Depth Layering** (essential to kill "flat AI wallpaper"):
   - **Foreground (FG)**: Soft out-of-focus frame element (rain-streaked window edge, doorway jamb, passing blurred shoulder, table edge).
   - **Midground (MG)**: Primary subject + playable action on the focal plane.
   - **Background (BG)**: Readable set landmark + motivated practical light source (neon sign, streetlamp, window grid).
3. **Aspect Ratio Composition Discipline**:
   - **16:9 / 2.39:1 (Widescreen)**: Exploit horizontal blocking, two-shots, environmental storytelling, left-to-right spatial progression.
   - **9:16 (Vertical / Short Drama)**: Stack depth vertically (FG bottom / MG center / BG top); place eyes in upper-third (`30%–38%` from top) to leave safe zone for bottom subtitles (`bottom 18%`).

---

## 4. Motivated Camera Movement Rules

Every non-static `camera_move` MUST declare a motive (`follow`, `reveal`, `compress_distance`, or `re-establish_axis`). **One primary move per shot** — never chain "dolly in then whip pan then crane up" inside a single 5-second AI clip.

| Camera Move | Mechanical Feel | Best Narrative Motive | AI Stability Tier |
|---|---|---|---|
| **Locked-Off / Static** | Tripod stability, zero drift | Tension, comedy timing, visual punchline, dialogue clarity, low-cost still-to-video | **Tier 1 (Highest)** |
| **Slow Push-In (Dolly In)** | Smooth forward Z-axis glide | Realization, rising tension, isolating character's inner decision | **Tier 1 (High)** |
| **Slow Pull-Back (Dolly Out)** | Steady backward Z-axis retreat | Reveal context/isolation, scene conclusion, emotional detachment | **Tier 1 (High)** |
| **Lateral Tracking (Truck)** | Parallel sideways glide | Following walking character across a corridor/street; preserves `screen_direction` | **Tier 2 (Medium)** |
| **Slow Pan / Tilt** | Pivoting on tripod head | Connecting subject to off-screen object/threat; revealing tall architecture | **Tier 2 (Medium)** |
| **Handheld Micro-Breathing** | Subtle organic sway (1–2% frame) | Intimate drama, urgency, documentary realism | **Tier 2 (Medium)** |
| **Orbit / 360° Arc** | Circular path around subject | Hero reveal, product turntable (commercial), dramatic turning point | **Tier 3 (High Drift Risk — keep ≤45° arc for characters)** |

---

## 5. Optical & Lens Presets for Production

- **Rainy Night Urban Drama (e.g., Taipei Night)**: `35mm anamorphic or spherical cine prime, T2.0, subtle halation around sodium/neon highlights, wet asphalt specular reflections, shallow-medium DOF, 24fps 180° shutter motion blur`.
- **Commercial Product Hero**: `85mm macro/cine prime, T2.8–T4.0 (keep full product logo sharp), clean tabletop reflections, controlled studio softbox highlights, slow 15° slider glide`.
- **Low-Hardware / Zero-Cost Animated Pre-viz**: Lock camera to `static`, `slow_push_in`, or `lateral_pan` using clean 2D Ken Burns / parallax transforms in FFmpeg or HTML/SVG; avoid complex 3D perspective warps.

---

## 6. Director's Pre-Flight Camera Checklist
- [ ] Does every shot specify focal length class (wide / normal / tele) consistent with adjacent cuts?
- [ ] Are FG / MG / BG depth layers explicitly defined to prevent flat framing?
- [ ] Does every camera move have a single clear motive and valid start/end compositions?
- [ ] For 9:16 vertical shots, is the bottom 18% clear of critical action/faces for subtitles?
