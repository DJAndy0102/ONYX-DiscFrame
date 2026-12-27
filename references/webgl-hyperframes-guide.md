# WebGL / Three.js & HyperFrames Production Route (`M2_3D_RENDER`, Zero-Cost Local Tools)

Use this route when:
1. The shot calls for **3D WebGL / Three.js scenes, motion graphics, kinetic typography, sci-fi HUDs, data visualizations, product showcases, or stylized animation**, OR
2. The user's machine has **no GPU video model and no Blender installed**, but has **Node.js + a local browser (Chrome / Edge / Chromium) + FFmpeg**.

All local rendering paths below are **100% free (no cloud render fees, no paid subscriptions)**.

---

## 1. Path A — HyperFrames CLI (Apache-2.0 Open-Source Local Renderer)

HyperFrames turns a plain HTML/CSS/JS composition (with `data-start`, `data-duration`, `data-track-index` attributes) into a deterministic MP4 via headless Chromium's `beginFrame` API + FFmpeg.

- **Cost**: `$0` locally (Apache-2.0 CLI). Paid HyperFrames Pro plans are only for optional cloud AI generation credits—do **not** require a paid account.
- **Prerequisites**: Node.js 22+, FFmpeg, local Chromium/Chrome.
- **Core HTML timeline attributes**:
  - `data-start="0"` (seconds) and `data-duration="4.0"` (seconds)
  - `data-track-index="1"` (layer stacking order)
  - `data-volume="0.8"` (audio track gain)
  - Supports **Three.js / WebGL**, **GSAP**, **Lottie**, **CSS / WAAPI**, and **Canvas2D** via seekable frame adapters.

### Direct CLI / Adapter Invocation

The published CLI takes the composition's folder, and the adapter passes it.
A page not named `index.html` needs a CLI version with `--composition`. The
root element needs `data-composition-id`, `data-width`, `data-height` and
`data-duration`, or the CLI refuses the page. The bundled template has them.

During `director.py --render` each page is copied alone into its own folder.
Put images, fonts and scripts inside the page (data URIs, inline scripts). A
picture linked from beside the page is not copied and stays blank.

```bash
# Via ONYX lightweight adapter (enforces safe paths, dry-run, and M2 provenance)
python scripts/adapters/hyperframes_adapter.py \
  --base-dir . \
  --composition assets/workflows/hyperframes_webgl_template.html \
  --shot-id s01 \
  --duration 4.0 \
  --aspect 16:9 \
  --output clips/s01.mp4
```

---

## 2. Path B — Zero-Framework Local WebGL / Three.js + Browser Capture

If HyperFrames is not installed, any coding agent can render `assets/workflows/hyperframes_webgl_template.html` (which exposes `window.__ONYX_SEEK__(timeSeconds)`):
1. Open the local HTML file in headless Chrome/Edge (via existing Playwright/Puppeteer or local Chromium DevTools Protocol on loopback).
2. Loop `frame = 0 .. total_frames - 1`: evaluate `window.__ONYX_SEEK__(frame / fps)`, capture PNG frame.
3. Pipe frames to FFmpeg (`ffmpeg -y -framerate 24 -i frame_%05d.png -c:v libx264 -pix_fmt yuv420p shot.mp4`, or use the OS hardware encoder from `references/os-native-media-guide.md`).

### Reading the shot plan

`director.py --render` copies each graphic shot's own composition and injects
the shot as `window.__ONYX_SHOT__` (action, dialogue, duration, timed
beats and the other shot fields). Set `html_entry` on the shot, relative to the project. A missing
`html_entry` file is an error. A shot without one uses the bundled demo page,
which is previz only and is refused as film.

---

## 3. Quality Guardrails & Motion Gate Compliance

- **Never disguise a slideshow as WebGL/HyperFrames**: Placing a static photo in `<img>` and applying CSS `transform: scale()` / `translate()` is still a Ken Burns slideshow and **will be rejected** by `scripts/core/motion_gate.py --mode film` (`REJECT_KEN_BURNS_PAN_ZOOM`).
- **Build real multi-element or 3D motion**: Animate independent 3D meshes, camera parallax, lighting shifts, particle physics + moving subjects, or kinetic layered graphics.
- **Do not lower original film quality**: If a live-action realistic human drama shot was requested and the user wants photorealism, do **not** silently substitute abstract WebGL shapes without telling the user—offer `minimal_run_plans` or confirm stylized/hybrid direction first.

---

## 4. Minimal Free Provisioning (If HyperFrames Is Missing)

Ask the user before installing:
- **Check local browser & Node**: `probe_env.py` reports `native_media.browsers` and `native_media.hyperframes_cli`.
- **Install HyperFrames CLI locally (Apache-2.0, free)**: `npm install -g hyperframes` (or run per-project via `npx hyperframes init` + `npx hyperframes render`).

## Style Fidelity Guardrail

- `HyperFramesAdapter` is wired in `scripts/core/orchestrator.py` **strictly** for `production_intent == "graphic"` shots (titles, UI/HUD overlays, kinetic typography, data motion graphics). Never silently substitute WebGL or cartoon graphics for a photorealistic live-action brief without explicit user approval.
