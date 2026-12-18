# Lighting, Color Science, Materiality & Depth Continuity

> **Module Role**: Cinema lighting ratios, color temperature discipline, PBR-style surface materiality, and cross-shot look locking.
> **Maps to**: `shotlist.schema.json` (`prompt`, `space`), `continuity-ledger.schema.json` (`scene`, `time`).
> **Core Principle**: AI models default to flat, over-saturated, front-lit "commercial stock" imagery unless you explicitly specify **light direction, motivated practical source, shadow side, and color temperature contrast**.

---

## 1. Motivated Lighting Architecture

Every scene MUST define a **Lighting Blueprint** before writing shot prompts:

1. **Key Light (Motivated Source + Direction + Quality)**:
   - Name the physical source (`rain-streaked convenience store neon`, `overcast north window`, `overhead tungsten pendant`, `studio diffused overhead softbox`).
   - State direction relative to camera (`side-lit 45° from screen-left`, `3/4 backlit`, `top-down`).
   - State quality (`hard crisp shadow edges` vs `soft diffused wrap`).
2. **Fill & Contrast Ratio (The "Cinema" Switch)**:
   - **High-Key (2:1 ratio)**: Comedy, bright daylight commercial, clean tech product.
   - **Natural Drama (4:1 ratio)**: Everyday realism, balanced shadow detail.
   - **Chiaroscuro / Noir / Rainy Night (8:1 to 16:1 ratio)**: Deep readable shadows (`never crushed pure #000000`), bright motivated practical highlights.
3. **Rim / Hair / Kicker Light**:
   - Crucial for separating dark clothing/hair from night backgrounds (e.g., `cool cyan streetlamp rim light along wet shoulders and umbrella edge`).
4. **Negative Fill**:
   - Explicitly specify `unlit shadow side of face falls into soft darkness` to stop AI generators from adding fake symmetrical studio fill.

---

## 2. Color Temperature & Cinema Palettes

Lock **two dominant hues + one accent** per scene in the project's visual bible. Never mix random rainbow lighting unless motivated by a neon street.

| Visual Scenario | Key / Practical Temp | Ambient / Shadow Temp | Accent / Specular | Reference Palette Strategy |
|---|---|---|---|---|
| **Rainy Taipei Night Drama** | Warm tungsten / amber streetlamp (`2800K–3200K`) | Cool wet slate blue-cyan (`5600K–6500K`) | Red-orange brake lights / emerald-cyan shop signage | Warm-skin vs cool-rain split; wet asphalt acts as a mirror for color bounce. |
| **Clean Commercial Product** | Neutral daylight softbox (`5200K–5600K`) | Clean neutral grey or brand-tinted soft bounce | Crisp white specular edge highlight on glass/metal | Zero muddy color cast on hero product; true-to-brand label colors. |
| **Golden Hour Intimate** | Low warm sun backlight (`3200K–3800K`) | Soft cool sky fill (`6500K`) | Warm lens flare / hair rim | High dynamic warmth; long soft shadows. |
| **Sterile Sci-Fi / Thriller** | Overhead cool fluorescent (`4800K–5500K`, slight green bias) | Deep desaturated teal-charcoal | Amber warning LED / screen glow | Desaturated midtones (`-15%` saturation), controlled clinical contrast. |

---

## 3. Materiality & Surface Response (Anti-Plastic Guardrail)

AI video looks "AI-generated" primarily because skin, fabric, and surfaces lack realistic micro-texture and light response. Always anchor **3 physical surface cues** per shot:

- **Skin**: Natural pores, subtle sweat/rain sheen, subsurface light scattering on ears/cheeks; **forbid** airbrushed porcelain skin.
- **Fabric**: Visible weave (heavy cotton trench, matte wool, wet nylon beading water droplets, creased linen) — specify how weight folds during movement.
- **Environment Surfaces**:
  - **Wet urban**: Puddle reflections, beaded rain on glass, damp concrete darkening, subtle mist/steam catching backlight.
  - **Commercial tabletop**: Brushed aluminum anisotropic sheen, condensation droplets on chilled glass, matte ceramic micro-grain, soft tabletop contact shadow (proves object is grounded, not floating!).

---

## 4. Depth of Field, Atmospheric Perspective & Film Texture

- **Atmospheric Depth**: Use light haze, rain mist, or distant steam to separate foreground/midground/background luminance values (distant objects lift slightly in black level and drop in contrast).
- **Optical Imperfections (Subtle, Never Heavy Filters)**:
  - Fine organic 35mm film grain (prevents synthetic plastic smoothness and reduces banding in dark night skies).
  - Subtle highlight roll-off / halation around bright practical bulbs (avoids harsh digital clipping).
- **Cross-Shot Color Continuity Rule**:
  - Lock **time of day, weather state, key light side, and color grade descriptor** verbatim across every shot in the same scene.
  - When cutting from exterior rainy street to interior cafe, record the lighting transition in `continuity-ledger.json` (`exterior: 6000K wet cyan -> interior: 3000K warm tungsten`).
  - For final assembly (`scripts/assemble.py`), apply a single unified color-grade pass or consistent reference keyframe grade rather than per-shot random LUTs.
