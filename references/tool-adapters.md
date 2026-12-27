# Tool Adapters: Detection, Zero-MCP Drivers, and Degradation

This skill is vendor-neutral and does **not** require a video MCP server. When the host agent has no built-in video model, ONYX probes the local machine (`scripts/probe_env.py`) and drives installed local engines directly through pure Python standard-library adapters:

- **`scripts/adapters/comfyui_adapter.py`** (`M3_NEURAL_VIDEO`): loopback-only (`127.0.0.1:8188`) HTTP API driver with schema-based parameter mapping (`assets/workflows/*.workflow.json` + `*.schema.json`) and pre-flight `/object_info` dependency checking.
- **`scripts/adapters/blender_adapter.py`** (`M2_3D_RENDER`): headless `blender -b -P` CLI driver (`assets/workflows/blender_shot_template.py`).
- **`scripts/adapters/animatic_adapter.py`** (`M1_ANIMATIC_STILLS`): offline geometric timing pre-viz ONLY.

Nothing in this package contacts external internet hosts by itself.

## Capability detection (stage 0.5, record in DECISIONS.md)

Run `python scripts/probe_env.py` first, then record verified host + local capabilities:

| Capability | Examples | If absent |
|---|---|---|
| Local neural video (`M3_NEURAL_VIDEO`) | ComfyUI (`127.0.0.1:8188`) + Wan 2.2 / LTX-2.3, or host video API | Check Blender (`M2_3D_RENDER`); if GPU exists without server/weights, ask user to start/download before falling back |
| Local 3D render (`M2_3D_RENDER`) | Blender headless CLI (`blender -b -P`) | Report `BLOCKED_NO_VIDEO_BACKEND` if you are to render; offer preview-only pre-viz, authorized cloud, or prompts the user pastes by hand |
| Image generation/editing | ComfyUI FLUX/SDXL/Z-Image or host image tool | text-only identity blocks; no reference binding |
| Character reference binding | ingredients/element/character-ref features | first-frame anchoring per shot |
| TTS / voice | any speech synthesis | dialogue as subtitles; silent film with bed |
| Music/SFX generation or library | generative audio, stock | ambience-only or silent; note in delivery |
| Editing | ffmpeg (bundled assemble.py), NLE, editor tool | deliver ordered clips + manifest |
| Filesystem + Python | required for scripts | run validation mentally against qc-rubric |

## Adapter contract (what a wired-up generator must accept/return)

Input per shot: prompt text, negative constraints, identity block, reference
image paths (character + scene plate), duration, aspect ratio, seed (optional),
dialogue line (optional), audio notes.
Output: clip file path, `motion_class` (`M3_NEURAL_VIDEO` | `M2_3D_RENDER` | `M1_ANIMATIC_STILLS`), actual duration/resolution, seed/parameters used,
cost charged, failure reason if any, and `provenance.backend`.

Model-family prompt shaping (verify current official docs before generating):

- **Wan 2.2 (Local ComfyUI, Apache-2.0)**: clear subject motion + camera movement + lighting continuity; best paired with approved still start frame (`Wan22ImageToVideoLatent`).
- **LTX-2.3 / 2.5 (Local ComfyUI)**: visual action + synchronized audio cues in one coherent description; check commercial revenue terms ($10M threshold).
- **Veo-style**: camera/cinematography first, then subject, action, context, style/ambiance; reference ingredients and first/last frames when offered.
- **Kling-style**: subject + subject motion + scene + one main camera move + lighting/mood; element binding for characters when offered.
- **Runway-style image-to-video**: the image already says what it looks like; prompt describes motion only.
- **Seedance-style**: reference tags + timeline segments; keep one action per segment.

### Say what the tool cannot carry

Mark each requirement `native`, `prompt`, `post` or `cannot` for the chosen
tool before generating. Typical starting points, to be checked every time:

| Decision | Usual carrier | If the tool cannot |
|---|---|---|
| Framing, one camera move | `native` or `prompt` | Use a start frame; lock the camera |
| One visible reaction | `prompt` | Hold a still face; let sound carry it |
| Two reactions in order | `prompt`, fragile | Split into two shots |
| Exact cut point | `post` | Generate longer, trim in the edit |
| Sound before picture | `post` | Make the sound separately, overlap in an editor |
| Who knows what | shot order | Never write it in the prompt |
| Repeated identical sound | `post` | Reuse one master recording |

## Motion Fidelity & Degradation levels (promise only what the level supports)

- **L3 Film (`M3_NEURAL_VIDEO`)**: true neural video + audio + edit → finished film (passes `motion_gate.py --mode film`).
- **L2 3D / Silent Film (`M2_3D_RENDER` or silent `M3`)**: real 3D animated render or true motion video without TTS/music → finished film (passes `motion_gate.py --mode film`).
- **L1 Pre-viz / Animatic (`M1_ANIMATIC_STILLS`)**: storyboard stills + geometric timing preview → **PREVIEW ONLY**. Strictly rejected by `motion_gate.py --mode film`; NEVER deliver as a finished film.
- **L0 Paper**: no generation tools → validated shotlist, floor plan, prompts, sound plan.

## Built-in vs local engine adapters

`list_adapters()` returns `('animatic',)` for strict zero-dependency offline compatibility; `list_all_adapters()` returns `('animatic', 'comfyui', 'blender', 'hyperframes')`. See `references/production-routes-and-integrations.md`, `references/capability-provisioning.md`, and `docs/contracts.md`.
