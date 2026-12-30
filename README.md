# ONYX-DiscFrame v1.0.2

**Give every AI agent the ability to direct a film.**

An open-source, offline-first AI film directing and production skill. Turn a creative brief into a deliberate shot plan, maintain continuity, evaluate footage, and assemble approved takes — with the generation tools you already use.

[Download v1.0.2](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/download/v1.0.2/onyx-discframe-v1.0.2.zip) · [Release notes](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/tag/v1.0.2) · [繁體中文](README.zh-TW.md) · [MIT License](LICENSE)

![Python 3.10+ · Offline · MIT](assets/status.svg) [![HOL Guard](https://hol.org/api/registry/badges/plugin?slug=onyx-discframe-contributors%2Fonyx-discframe&metric=release&format=svg)](https://hol.org/registry/plugins/onyx-discframe-contributors%2Fonyx-discframe?utm_source=hol_marketplace&utm_medium=plugins_badge&utm_campaign=plugins&utm_content=onyx-discframe-contributors%2Fonyx-discframe)

## Film showcase

https://github.com/user-attachments/assets/1d831dc3-95c5-4428-8c2f-60b5d94ae12d

## Think like a director

Generating a clip is not the same as directing a film. Every shot should have a reason to exist: what it reveals, how it changes the audience's understanding, and why it cuts at that moment.

DiscFrame gives a compatible AI agent a structured directing workflow, rather than replacing its video generation engine.

| Capability | What it helps the agent decide or do |
|---|---|
| Scene decision card | Define the scene's purpose, audience knowledge, essential events, and reasons to hold or cut. Optional in v1.0.2. |
| Six montage methods | Choose a montage approach and explain why an alternative was rejected. |
| Shot planning & continuity | Track shot intent, character and asset references, screen direction, and continuity constraints. |
| Motion quality gate | Check that film shots contain dynamic footage; reject still-image substitutes. |
| Production & assembly | Coordinate approved clips, audio, subtitles, partial retakes and delivery checks. |

### Six montage methods

| Approach | Directing purpose |
|---|---|
| Narrative | Advance events and causal relationships. |
| Parallel | Connect separate actions or ideas through juxtaposition. |
| Cross-cut | Interleave actions to create tension or reveal their relationship. |
| Contrast | Create meaning through opposing images or situations. |
| Rhythmic | Shape the audience's experience through pacing and shot duration. |
| Metaphor | Suggest a meaning beyond the literal images. |

Read the [narrative and montage guide](references/narrative-montage.md) for the decision process, including when to hold, cut or leave space. These are directing instructions, not an automatic recut engine or a guarantee of artistic quality.

## Production workflow

**Brief → Scene & shot decisions → Generate or import footage → Continuity & motion QC → Assemble approved takes → Delivery review**

| Production route | How it works |
|---|---|
| Manual / cloud generation | Take the planned prompts to tools such as Google Flow, then import the returned clips. No local generation engine is required for this route. |
| Local rendering | Use separately installed Blender or ComfyUI adapters where supported. |
| Graphics & hybrid production | Combine approved video and 3D footage with HyperFrames graphic shots, audio and subtitles. |
| Offline previsualization | Use the built-in geometric animatic, shot board and checks without model weights or a paid API. |

## Quick start

**Option 1 — Release ZIP (recommended)**

Download [onyx-discframe-v1.0.2.zip](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/download/v1.0.2/onyx-discframe-v1.0.2.zip), extract it, and place the entire `onyx-discframe/` folder in your compatible agent host's skills directory. Keep [SKILL.md](SKILL.md) at the root. The folder name must match the skill name exactly. For example, Claude Code's personal skills directory is `~/.claude/skills/` and Codex uses `~/.agents/skills/`; for other agents, check their own documentation.

**Option 2 — Git**

```sh
git clone https://github.com/DJAndy0102/ONYX-DiscFrame.git onyx-discframe
cd onyx-discframe
```

If you use GitHub's **Download ZIP** for the main branch instead, rename the extracted `ONYX-DiscFrame-main` folder to `onyx-discframe`.

With Python 3.10+ and FFmpeg / ffprobe on PATH, use `cd` to enter the `onyx-discframe` folder, then run the offline demonstration:

```sh
python scripts/demo.py
```

No pip install, API key or network connection is needed for the built-in demo. Open the printed **board** path (or add `--open`) and select **Director Replay**. Use ← and → to step through the cuts. The command prints the exact MP4 path; pair it with the adjacent UTF-8 subtitles. The 55-second preview uses geometric marks and cut tones, not a finished cinematic render. Re-run with `--overwrite` to publish another version while keeping the previous media.

### Update

The skill does not update itself or tell you about new versions. To check, open `SKILL.md` and compare the `version` line near the top with the [latest release](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/latest).

- **Installed from a ZIP:** move your own project files out of the `onyx-discframe` folder, then replace the whole folder with the new one.
- **Installed with git:** run `git pull` inside the folder.

To get a notice from GitHub, choose **Watch → Custom → Releases** at the top of the repository page. You need a GitHub account for that.

### Board only

```sh
python scripts/render_board.py --base-dir . --shotlist assets/templates/shotlist.example.json --output board.html
```

## What's new in v1.0.2

- Optional scene decision cards and checks for required story events.
- Decision guidance for six montage methods; explain both the chosen approach and a rejected alternative.
- Manual and cloud footage import without requiring a local generation engine.
- Improved HyperFrames graphic-shot rendering and Windows compatibility.
- Hardened external process, path and system-voice handling; automated security scanning and pinned GitHub Actions.

Existing projects do not need to change their plans for the optional decision card. See the [full changelog](CHANGELOG.md) and [release notes](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/tag/v1.0.2).

## Security & verification

The v1.0.2 release records:

| Check | Result |
|---|---|
| Cross-platform CI | 13/13 jobs passed across Windows, macOS, Ubuntu (Python 3.10–3.13) and Debian 12. |
| Automated tests | 252 tests per CI job, with platform-specific expected skips. CI uses simulated engines. |
| HOL security scanner | 100/100 with the correct skill folder name; 94/100 in the differently named catalog-folder scenario. Optional Cisco deep scanning is not included. |
| Real rendering | Five-shot Linux integration test using HyperFrames 0.10.78 and Blender 4.0.2. Demonstrates pipeline execution, not artistic quality. |

Cross-platform tests run when the code changes, and a security scan runs on every push. GitHub Actions are pinned to exact revisions, with dependency update checks and a documented security reporting process.

[Security policy](SECURITY.md) · [Security scan methodology](docs/security-scan.md) · [Test evidence](tests/TEST_REPORT.md)

## Technical reference

<details>
<summary>Offline capability levels and quality checks</summary>

| Level | Available tools | Deliverable |
|---|---|---|
| L0 | Python alone | Shot checks, offline board, benchmark and score sheets |
| L1 | Add FFmpeg | Geometric MP4 animatic, subtitles and timing cues |
| L2 | Add your own video clips | Local assembly and optional stem mix |
| L3 | Add a host with authorized creative tools | Host-produced footage and supervised delivery |

The built-in animatic runs offline. An agent supplies the structured plan; optional local adapters invoke separately installed rendering engines. No model weights, paid cloud API implementation, or automatic artistic scoring is included.

```sh
python scripts/validate_shotlist.py assets/templates/shotlist.example.json --json
python scripts/qc_score.py assets/templates/shotlist.example.json --template
python scripts/run_benchmark.py --self-test
python -m unittest discover -s tests -v
```

Use `qc_score.py scores.json --shotlist plan.json` after inspection. Fill all applicable ratings and give reasons for allowed N/A values. Reference assets in the example describe fictional inputs. The preview needs none of those files.

Read [compatibility](docs/compatibility.md), [benchmark rules](benchmarks/README.md) and [source notes](docs/sources-and-licenses.md) before a production run.

For the earlier watch timing study, see the [four-shot plan](examples/aure.json) and [preview comparison](assets/aure.gif). The watch artwork requires a separate renderer.

</details>

<details>
<summary>Local video backends, pre-flight doctor and anti-slideshow gate</summary>

A compatible coding agent with filesystem and command-line access can probe local GPUs, ComfyUI (`127.0.0.1:8188`), and Blender without requiring a video MCP server. For film delivery, the anti-slideshow gate requires verified dynamic footage (`M3_NEURAL_VIDEO` / `M2_3D_RENDER`); passing motion checks does not guarantee artistic quality.

```sh
python scripts/probe_env.py
python scripts/director.py --shotlist examples/aure.json --auto-detect
python scripts/adapters/comfyui_adapter.py --workflow assets/workflows/wan22_ti2v_5b.workflow.json --schema assets/workflows/wan22_ti2v_5b.schema.json --deps-check
python scripts/core/motion_gate.py --manifest delivery.json --mode film
python scripts/doctor.py
python scripts/validate_shotlist.py examples/rainy_last_bus.json
```

The pre-flight doctor verifies FFmpeg execution, hardware encoders, GPU tier (`requires_gguf`, `comfy_launch_flags`), ComfyUI `UnetLoaderGGUF` availability, 30s duration budget (`scripts/core/budget_planner.py`), and free disk space before rendering.

See [Capability Provisioning](references/capability-provisioning.md) and [Reality Grounding Gate](references/reality-grounding-gate.md).

</details>

<details>
<summary>External integrations and advanced production routes</summary>

- **Cloud video tools (Veo / Kling / Runway / Luma / Hailuo / Seedance / Sora)**: Plan shots and approve `start_frame` stills first (**Stills-First Gate**), control spend via `director.py --available quoted-video --remaining <BUDGET> --video-seconds <SECONDS>`, then ingest returned clips into `motion_gate.py`, `audio_pipeline.py`, `assemble.py`, and `--replace` partial retakes. External services are not bundled API integrations.
- **Local ComfyUI (`M3_NEURAL_VIDEO`)**: Loopback `127.0.0.1:8188` automation with `VAEDecodeTiled`, `--fp16-vae` on AMD ROCm, OOM `4n+1` frame retry ladders, and `chain_from` last-frame chaining.
- **Blender + real 3D assets (`M2_3D_RENDER`)**: Reuse legally licensed characters, props and scene assets in a Blender shot script; pass `--asset-glb` / `--asset-fbx` to the bundled Blender template for supported assets, or load `.blend` assets in your custom script. `director.py --render ... --blender-script ...` coordinates rendering; each run hands your script the shot's plan data through `ONYX_SHOT_CONTEXT`. Without `--blender-script` the bundled template is previsualization only and is never delivered as a film shot. Reusing assets helps maintain identity and continuity but does not guarantee them.
- **Hybrid multi-engine + graphics**: Mix live-action/AI performance shots, 3D product shots and HyperFrames/Remotion graphic shots (`production_intent: "graphic"`) with studio WAVs or OS-native TTS.

See [Production Routes, External Integrations & Master Export Review](references/production-routes-and-integrations.md) for the full 4-step SOP and final delivery checklist.

</details>

## Known limitations

- DiscFrame is a directing and production skill, not a bundled video model or cloud video service.
- Real HyperFrames and Blender rendering for v1.0.2 was tested on Linux, not Windows or macOS. The v1.0.1 Blender acceptance used one Windows machine. ComfyUI film rendering has not passed real-machine acceptance.
- HyperFrames graphic pages render in isolation; images, fonts and scripts must be included in the page.
- The directing evaluation was developer-authored; finished-film artistic quality remains unvalidated. A passing decision card or security score does not establish cinematic quality or guarantee security.
- Automatic recut, J-cuts and L-cuts are not included in v1.0.2.
- Real GPU/model/driver configurations, external services and artistic quality require project-level validation.

## Documentation

[User guide](docs/user-guide.md) · [繁體中文](README.zh-TW.md) · [Agent skill](SKILL.md) · [CLI contracts](docs/contracts.md) · [Compatibility](docs/compatibility.md) · [Test evidence](tests/TEST_REPORT.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [License](LICENSE)

Built by ONYX Creative Lab in Taiwan. Feedback and contributions are welcome through [GitHub Issues](https://github.com/DJAndy0102/ONYX-DiscFrame/issues).
