# Autonomous Capability Probing & Zero-MCP Video Provisioning

When the host AI agent lacks a native video-generation tool or video MCP, **never silently degrade a film request into a still-image slideshow (Ken Burns pan/zoom + particle overlays)** and **never stop at a dead-end error**. Instead, probe the machine and proactively offer hardware-matched **Minimum Viable Execution Plans (`minimal_run_plans`)**.

## Step 1 — Probe local hardware and engines first (Stage 0.5)

Run the bundled zero-dependency prober:

```sh
python scripts/probe_env.py
```

It inspects:
- **GPUs & VRAM**: NVIDIA (`nvidia-smi`), AMD (`rocm-smi` / Windows CIM), and PyTorch CUDA/HIP availability.
- **Local ComfyUI**: loopback `http://127.0.0.1:8188/system_stats` + local install paths (`C:\ComfyUI`, `~/ComfyUI`, `$COMFYUI_DIR`) + discovered video weights (`.gguf`, `.safetensors` for Wan 2.2, LTX-2.3/2.5, HunyuanVideo, etc.).
- **Local Blender**: `blender --version` on PATH or standard Windows install path. On Windows it must be `blender.exe`, not a `.cmd` or `.bat` file.
- **Support tools**: `ffmpeg`, `ffprobe`, `wsl`, `docker`, `node`, `git`.
- **`minimal_run_plans`**: Automatically computed, hardware-tailored minimal setup options for ordinary PCs that have no video engines or weights installed yet.

## Step 2 — If no video engine is installed yet (Ordinary PC Protocol)

This step is for films that you are to render. If the user generates by hand in another tool such as Flow, a missing local engine is not a blocker: plan, give paste-ready prompts (`references/prompt-templates.md`), and take the returned clips through assembly and Step 4.

When `motion_gate_status == "BLOCKED_NO_VIDEO_BACKEND"` (for example, a clean Windows PC with an RTX 3070 8GB or a CPU-only laptop that has no ComfyUI, no Blender, and no models yet):

1. **Report the detected hardware in 1 plain sentence** (e.g. "Detected NVIDIA RTX 3070 8GB, no local video engine or weights installed yet").
2. **Present the `minimal_run_plans` returned by `probe_env.py` as 2–3 clear choices** (showing exact download size, cost, license, and expected speed):
   - **Plan A (Minimal Local AI Video — only when a discrete NVIDIA/AMD GPU is detected)**: Install ComfyUI Portable (or WanGP) + **Wan 2.2 TI2V-5B Q4_K_M** (~6.1 GB total, Apache-2.0, $0). On 8GB NVIDIA cards expect 480p–720p (~2–3 min per 5s shot); on 16GB AMD RX 9060 XT use ROCm 7.2 / WSL2 at 720p.
   - **Plan B (Lightweight Local 3D Engine — works on ANY PC including CPU-only)**: Install **Blender** (~350 MB, `winget install BlenderFoundation.Blender`) to immediately unlock `M2_3D_RENDER` real 3D camera, lighting, and skeletal animation without multi-GB AI downloads. Film shots also need a Blender scene script written for the plan; the bundled template only makes previz.
   - **Plan C (Zero Local Install — Cloud)**: Use free cloud GPU (Kaggle 30h/wk / Colab T4) or an authorized cloud video API for 720p–1080p `M3_NEURAL_VIDEO`.
   - **Plan D (By hand in another tool)**: The user pastes the prompts into a tool they already use and brings the clips back.
3. **Wait for the user to pick one plan** before any setup or rendering, then execute setup/provisioning autonomously (within host permissions) — OR only output an `M1` storyboard/timing preview if the user explicitly asks for preview-only.

## Step 3 — Zero-MCP execution paths (once ready)

### Path A: Local ComfyUI HTTP API (`M3_NEURAL_VIDEO`)
No MCP server is required. `scripts/adapters/comfyui_adapter.py` talks strictly to loopback (`127.0.0.1:8188`) using Python's standard library:

```sh
python scripts/adapters/comfyui_adapter.py --workflow assets/workflows/wan22_ti2v_5b.workflow.json --schema assets/workflows/wan22_ti2v_5b.schema.json --deps-check
python scripts/adapters/comfyui_adapter.py --workflow assets/workflows/wan22_ti2v_5b.workflow.json --schema assets/workflows/wan22_ti2v_5b.schema.json --shot-id s01 --prompt "..." --start-image plates/s01_start.png --duration 5 --output clips/s01.mp4
```

### Path B: Local Blender Headless CLI (`M2_3D_RENDER`)
```sh
python scripts/adapters/blender_adapter.py --script assets/workflows/blender_shot_template.py --shot-id s01 --duration 4 --aspect 16:9 --output clips/s01.mp4
```
This command makes a previz clip. `motion_gate.py --mode film` refuses clips recorded as `previz_only`.

## Step 4 — Mandatory Motion Gate before delivery

Before claiming a film is complete, run:
```sh
python scripts/core/motion_gate.py --manifest project/delivery.json --mode film
```
If any shot is `M1_ANIMATIC_STILLS` or lacks verified `motion_class` + `provenance`, `motion_gate.py` exits with code `1` (`SLIDESHOW_REJECTED`). Do not bypass this gate.
