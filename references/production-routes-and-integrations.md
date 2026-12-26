# Production Routes, External Integrations & Master Export Review

**ONYX DiscFrame V1** is a **production controller, continuity guard, motion verifier, and automated post-production pipeline**—not a single monolithic rendering model. Treat it as the studio control room that plans shots, enforces 180-degree geography and character lock, gates budgets, verifies real pixel motion (`motion_gate.py`), mixes audio/subtitles (`audio_pipeline.py`), and assembles atomic masters (`assemble.py` / `director.py --replace`), while delegating pixel generation to whichever local software, 3D asset pipeline, or authorized cloud API fits the project best.

---

## 1. Four Recommended Production Routes

### Route A — Cloud Video APIs + Stills-First Gate (Best for Cinema-Grade Live Action)
- **External engine/API candidates**: Veo, Kling, Runway, Luma, Hailuo, Seedance, Sora, or separately operated remote GPU generation. The host must invoke those services with authorization and ingest the returned clips; they are not direct integrations shipped by this repository.
- **Workflow**:
  1. Lock story, 180-degree axis, and identity blocks in `shotlist.json`, `geography.json`, and `asset-registry.json` (`validate_shotlist.py` → 0 errors).
  2. Generate and approve character sheets + per-shot `start_frame` stills first (**Stills-First Gate**). Never spend video budget before visual approval.
  3. Use `director.py --shotlist plan.json --available quoted-video --remaining <BUDGET> --video-seconds <MAX_S>` to prioritize `performance` shots and estimate costs without unauthorized spending.
  4. Render approved shots via the authorized cloud API (optionally chaining last frames across adjacent shots).
  5. Ingest returned clips into ONYX for strict pixel verification (`scripts/core/motion_gate.py --mode film`), zero-cost or pro audio mixing (`scripts/core/audio_pipeline.py`), and atomic assembly (`scripts/assemble.py`).

### Route B — Local Zero-Cost Neural Video (`M3_NEURAL_VIDEO` via ComfyUI)
- **Compatible environments**: NVIDIA CUDA (8–24GB+ VRAM; GGUF Q4 required for <14GB) or Linux / WSL2 AMD ROCm (`16GB+` VRAM).
- **Workflow**: Run a local loopback ComfyUI server (`127.0.0.1:8188`) with the hardware-recommended flags from `scripts/doctor.py` (e.g., `--reserve-vram 3 --disable-pinned-memory --fp16-vae` on AMD ROCm). Run `director.py --shotlist plan.json --render delivery/v1` to automatically upload `start_frame`, use `VAEDecodeTiled`, step down on OOM (`4n+1` frame alignment), extract `chain_from` last frames, verify pixel motion, and assemble `film_master.mp4`.

### Route C — Local 3D Cinema (`M2_3D_RENDER` via Blender + Real Assets)
- **Compatible software & asset sources**: Blender (Cycles GPU / EEVEE Next) paired with legally licensed rigged `.glb` / `.fbx` / `.blend` assets (e.g., Mixamo characters/animations, Poly Haven environments/HDRIs, Sketchfab CC-BY/CC0 props, or AI-generated 3D meshes from Hunyuan3D / Meshy).
- **Critical quality rule**: Do **not** build hero human actors out of procedural Python cylinders/spheres. Load licensed rigged character/environment assets in your Blender shot script (`--asset-glb` / `--asset-fbx` are options of the bundled Blender template), and use Python for staging, camera choreography, lighting, VFX, and headless rendering (`director.py --render ... --blender-script ...`). Without `--blender-script`, the bundled template is previz only and is refused as film. This route supports product ads, architecture, stylized animation and reusable characters; actual identity consistency and visual fidelity still require review.

### Route D — Hybrid Multi-Engine Production (Best for Commercials & Short Films)
Combine engines within a single `shotlist.json` based on `production_intent`:
- `performance` (hero acting / dialogue close-ups) → Authorized Cloud Video API or local `M3_NEURAL_VIDEO`.
- `motion` (product turntables / camera flythroughs / 3D props) → Blender `M2_3D_RENDER` with real 3D models.
- `graphic` (titles, HUDs, charts, price cards, UI motion) → `HyperFramesAdapter` (HTML/CSS/WebGL) or external motion tools (Remotion / After Effects).
- **Audio upgrade**: Replace or supplement OS-native TTS with external studio voice/SFX WAVs (ElevenLabs, Fish Audio, DAW stems), then let `assemble.py` mix, duck BGM, align SRT, and publish atomically.

---

## 2. Standard 4-Step Production SOP

| Stage | Command / Gate | Goal |
| :--- | :--- | :--- |
| **1. Plan & Preview ($0)** | `init_project.py` → `validate_shotlist.py` → `director.py --preview` | Verify continuity, 180-degree axis, timing, and `board.html` before any video rendering. |
| **2. Stills-First Gate** | Generate & approve character sheets + `start_frame` per shot | Lock faces, wardrobe, composition, and lighting before spending GPU time or API credits. |
| **3. Render & Motion Gate** | `director.py --render` or external API/NLE clip ingest + `motion_gate.py --mode film` | Produce real dynamic clips and reject static slideshows or Ken Burns fakes. |
| **4. Partial Retake & Ship** | `director.py --retake s04` or `director.py --from-edit <manifest> --replace s04 new_s04.mp4 --output v2.mp4` | Replace only weak shots without touching approved takes or overwriting prior masters. |

---

## 3. Master Delivery & Export Review Checklist

Before marking a delivery final, verify every item with actual media evidence (`ffprobe`, frame inspection, playback) rather than assuming render exit code `0` means visual pass:

| Check | Requirement | Evidence / Verification |
| :--- | :--- | :--- |
| **Container & Streams** | MP4 (`H.264` + `AAC 48 kHz`), exact target resolution, aspect ratio, and FPS (`24`/`30`) | `ffprobe -show_streams -show_format` |
| **Full Decode & Timing** | Decodes cleanly from first to last frame; total duration matches `shotlist.json` (or discloses `duration_shortfall_s`) | `delivery_manifest.json` + playback check |
| **Real Motion & Cut Hygiene** | Passes `motion_gate.py --mode film` (`frozen_frame_ratio` clean, zero unintended black frames or dropped assets) | `motion_gate` report + cut-point review |
| **Color & Framing** | Consistent tone/exposure across cuts; no cropped heads, clipped highlights, or broken LUT/color tags | Keyframe / contact-sheet inspection |
| **Audio & Subtitles** | Dialogue audible over ducked BGM, no clipping/desync, SRT timestamps aligned and within safe area | Playback + `film_master.srt` check |
| **Rights & Provenance** | Commercial rights verified for all external APIs/assets/fonts/audio; `delivery_manifest.json` archived | `DECISIONS.md` + `delivery_manifest.json` |
