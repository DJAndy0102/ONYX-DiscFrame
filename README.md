# ONYX DiscFrame V1

**Give every AI agent the ability to direct a film.**

[繁體中文](README.zh-TW.md) · [CLI contracts](docs/contracts.md) · [Test evidence](tests/TEST_REPORT.md) · [MIT](LICENSE)

![Python 3.10+ · Offline · MIT](assets/status.svg)

> “Make a 12-second vertical watch spot. Start on the copper bezel.
> Keep the first two shots and pull back for the third.”

Install the folder with SKILL.md in your agent's skills directory. Give
it the brief above or a reference of your own. The host interprets the
brief and supplies artwork and footage. The skill plans the cuts, checks
continuity, previews timing and assembles approved takes.

![Left: built-in timing study. Right: separately rendered watch concept](assets/aure.gif)

**Left · built-in preview** / **Right · external Canvas animation**.
Both use [four three-second shots](examples/aure.json). The watch artwork
requires a separate renderer. The standard demo below is a nine-shot
restaurant scene. Look for a misplaced table and a reversed entrance.

### First run

Download the skill into a folder named `onyx-discframe`. The folder name
must match the `name` field in SKILL.md. Clone with the folder name given
explicitly:

```sh
git clone https://github.com/DJAndy0102/ONYX-DiscFrame.git onyx-discframe
cd onyx-discframe
```

If you use GitHub's **Download ZIP** instead, rename the extracted
`ONYX-DiscFrame-main` folder to `onyx-discframe`. A ZIP attached to a
[release](https://github.com/DJAndy0102/ONYX-DiscFrame/releases), when one
is published, already extracts to `onyx-discframe/`. Then run the following
with Python 3.10+ and FFmpeg / ffprobe on PATH. No pip install, API key or
network connection is needed for the demo.

```sh
python scripts/demo.py
```

Open the printed **board** path (or add `--open`) and select **Director Replay**. Use ← and → to
step through the cuts. The command prints the exact MP4 path. Pair it with
the adjacent UTF-8 subtitles. The 55-second preview uses geometric marks
and cut tones. Re-run with `--overwrite` to
publish another version and keep the previous media.

<br clear="right">

### Board only

```sh
python scripts/render_board.py --base-dir . --shotlist assets/templates/shotlist.example.json --output board.html
```

### Workflow

| Level | Available tools | Deliverable |
|---|---|---|
| L0 | Python alone | Shot checks, offline board, benchmark and score sheets |
| L1 | Add FFmpeg | Geometric MP4 animatic, subtitles and timing cues |
| L2 | Add your own video clips | Local assembly and optional stem mix |
| L3 | Add a host with authorized creative tools | Host-produced footage and supervised delivery |

The built-in animatic runs offline. An agent supplies the structured plan;
optional local adapters invoke separately installed rendering engines. No
model weights, paid cloud API implementation, or automatic artistic scoring
is included.

```sh
python scripts/validate_shotlist.py assets/templates/shotlist.example.json --json
python scripts/qc_score.py assets/templates/shotlist.example.json --template
python scripts/run_benchmark.py --self-test
python -m unittest discover -s tests -v
```

Use `qc_score.py scores.json --shotlist plan.json` after inspection. Fill
all applicable ratings and give reasons for allowed N/A values. Reference
assets in the example describe fictional inputs. The preview needs none
of those files. To install as an agent skill, copy the whole onyx-discframe
folder to your host's skills directory, retaining SKILL.md at its root and
keeping the folder name `onyx-discframe` so it matches the skill's `name`.

Read [compatibility](docs/compatibility.md), [benchmark rules](benchmarks/README.md)
and [source notes](docs/sources-and-licenses.md) before a production run.

## V1 — Zero-MCP Local Video Backends & Anti-Slideshow Gate

A compatible coding agent with filesystem and command-line access can probe local GPUs, ComfyUI (`127.0.0.1:8188`), and Blender without requiring a video MCP server. For film delivery, the anti-slideshow gate requires verified dynamic footage (`M3_NEURAL_VIDEO` / `M2_3D_RENDER`); passing motion checks does not guarantee artistic quality.

```sh
python scripts/probe_env.py
python scripts/director.py --shotlist examples/aure.json --auto-detect
python scripts/adapters/comfyui_adapter.py --workflow assets/workflows/wan22_ti2v_5b.workflow.json --schema assets/workflows/wan22_ti2v_5b.schema.json --deps-check
python scripts/core/motion_gate.py --manifest delivery.json --mode film
```

See [Capability Provisioning](references/capability-provisioning.md) and [Reality Grounding Gate](references/reality-grounding-gate.md).

## Pre-Flight Doctor & 11-Shot Real-Machine Acceptance

```sh
python scripts/doctor.py
python scripts/validate_shotlist.py examples/rainy_last_bus.json
```

`scripts/doctor.py` verifies FFmpeg execution, verified hardware encoders, GPU tier (`requires_gguf`, `comfy_launch_flags`), ComfyUI `UnetLoaderGGUF` availability, 30s duration budget (`scripts/core/budget_planner.py`), and free disk space before rendering.

## Production Routes & External Integrations

ONYX DiscFrame V1 acts as a **production controller, continuity guard, pixel motion gate, and automated post-production pipeline** that pairs cleanly with external engines and software:

- **Cloud Video APIs (Veo / Kling / Runway / Luma / Hailuo / Seedance / Sora)**: Plan shots and approve `start_frame` stills first (**Stills-First Gate**), control spend via `director.py --remaining <BUDGET>`, then ingest returned clips into `motion_gate.py`, `audio_pipeline.py`, `assemble.py`, and `--replace` partial retakes.
- **Local ComfyUI (`M3_NEURAL_VIDEO`)**: Loopback `127.0.0.1:8188` automation with `VAEDecodeTiled`, `--fp16-vae` on AMD ROCm, OOM `4n+1` frame retry ladders, and `chain_from` last-frame chaining.
- **Blender + Real 3D Assets (`M2_3D_RENDER`)**: Reuse legally licensed characters, props and scene assets in a Blender shot script; pass `--asset-glb` / `--asset-fbx` to the bundled Blender template for supported assets, or load `.blend` assets in your custom script. `director.py --render ... --blender-script ...` coordinates rendering; each run hands your script the shot's own plan data through `ONYX_SHOT_CONTEXT`. Without `--blender-script` the bundled template is pre-visualisation only and is never delivered as a film shot. Reusing assets helps maintain identity and continuity but does not guarantee them.
- **Hybrid Multi-Engine + Graphic Motion**: Mix live-action/AI performance shots, 3D product shots, and `HyperFrames`/Remotion graphic shots (`production_intent: "graphic"`) with studio WAVs or OS-native TTS.

## Release validation and limits

The offline CI matrix was verified on Windows, Ubuntu and macOS with Python 3.10–3.13, plus Debian 12 (13 jobs). See [test evidence](tests/TEST_REPORT.md) for the platform-specific skip and scope. That CI run covers V1.0.0. The V1.0.1 real-machine test used one Windows machine: a Blender film was rendered and accepted, while ComfyUI rendering has not passed a real-machine acceptance. Changes are listed in the [changelog](CHANGELOG.md). Real GPU/model/driver configurations, third-party services and artistic quality require separate project-level validation. Photorealistic characters, animation assets and external generators are not included; the GIF demonstrates timing and a separate illustrative render, not a one-click cinema benchmark.

The next version is under review. It adds an optional scene decision card, guidance for choosing between six montage methods ([how it works](references/narrative-montage.md)), and an automatic [security scan](docs/security-scan.md) of every change. The card records decisions. It does not edit the film, and passing its checker says nothing about artistic quality.

See [Production Routes, External Integrations & Master Export Review](references/production-routes-and-integrations.md) for the full 4-step SOP and final delivery checklist.
