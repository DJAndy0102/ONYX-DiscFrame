# Changelog

## Unreleased

On `main` after V1.0.2. The skill's instructions and scripts are the same as in V1.0.2, and none of this is in the `v1.0.2` tag or its download.

- The repository can be installed as a Codex plugin. `.codex-plugin/plugin.json` describes it for plugin catalogs, with an icon and screenshots made with the bundled demo. The existing ways to install the skill still work.
- Codex now shows the skill as `onyx-discframe:onyx-discframe`, because it finds a plugin manifest next to `SKILL.md`.
- The security scan runs in two gated views, as a plugin and as a plain skill, so the manifest does not reduce what is checked.
- `PRIVACY.md` says what stays on your computer and when data can leave it. The project itself collects nothing.
- `docs/user-guide.md` is a step-by-step guide for new users. The plugin manifest's `documentationUrl` points to it.

## V1.0.2

The `v1.0.2` tag is the release. Nothing here is in the `v1.0.1` tag or its download.

**Safety and operations**

- Every GitHub Action is pinned to a full commit SHA and runs on Node.js 24. Dependabot checks for updates weekly.
- The official HOL scanner runs on every pull request and every push to `main`. The gate is a score of 95 with nothing at high severity or above. Reporting to HOL, online probing and extra permissions stay off.
- Dialogue text is handled more strictly on its way to the Windows and macOS system voices. Update if you use the system voices.
- Local programs are found only in the full folder paths on `PATH` and started by full path. System programs come from the system folder. On Windows, Blender, FFmpeg and Node.js must be `.exe` files. A HyperFrames install from npm is still found and started.
- A shot ID must be usable as a file name before it can be rendered. Chinese, other Unicode, spaces and most punctuation stay valid. The validator warns about the rest with `BAD_SHOT_ID`.
- `SECURITY.md` explains private reporting. `docs/security-scan.md` explains the scan records and the release package checks. Tests check the skill name, folder names, letter case, front matter and referenced paths.

**Directing**

- An optional scene decision card (`schemas/scene-decision.schema.json`) records what a scene must do, who knows what, why each shot stays, where to hold or cut, and what the edit still has to do. `scripts/check_scene.py` checks its structure and references. It cannot judge taste, and a card never changes how the pipeline renders or assembles.
- `references/narrative-montage.md` teaches the choice between six montage methods: narrative, parallel, cross-cut, contrast, rhythmic and metaphor. It names at least one rejected method, and it covers story turns, information gaps, holds and silence, acting reactions, and translation to different video tools.
- If you generate clips by hand in another tool such as Flow, a missing local engine no longer stops the work. You get paste-ready prompts, and the clips you bring back go through the same assembly and motion check. Dialogue is written in the form the tool takes, with or without quotes. Still images are never passed off as film.
- Conflicting advice on shot length, action cuts and sound overlaps is settled. The 2 to 8 second rule belongs to generation. Cut length follows what the viewer needs.

**Rendering**

- `graphic` shots render with the published HyperFrames CLI. V1.0.1 gave it a file where it takes a folder, so every such shot failed.
- The bundled HyperFrames page has the attributes the CLI asks for. It is still previz only.
- Shot IDs that end in a space or a period work with HyperFrames too.
- What Blender and HyperFrames print no longer matters to a render on Windows systems with a non-UTF-8 code page. A failed render no longer blames FFmpeg.

**Not included**: a recut command, J-cuts or L-cuts in the bundled assembler, and any change to the shotlist contract. Existing projects work as before. See the [test report](tests/TEST_REPORT.md) for what was run and what was not.

**Known limitations**

- A `graphic` shot's page is rendered alone. Put its images, fonts and scripts inside the page. A picture linked from beside the page stays blank.
- Real HyperFrames and Blender were run for this version on Linux only, not on Windows or macOS.
- ComfyUI rendering has not passed a real-machine acceptance.
- The directing comparison in the test report is the builder's own. No second vendor's agent has run it, and nobody has judged a finished film.

## V1.0.1

Local generation preflight, per-shot resume, audio routing, motion checks and the split between technical and human review.

- **F1, approved clips are kept**: a shot that passes stays approved, and a later run reuses it only while its shot data, workflow and model, assets, parameters and gate version are unchanged. Rejected clips are kept apart and cannot enter the film. Shots that share one Blender script share its hash, so editing that script renders all of them again.
- **F2, model preflight**: local models are matched to the workflow by family, version, scale and format. A missing loader model stops the run before submission. Size, frame step and timeout come from each workflow's schema.
- **F3, last frame, subtitles and audio**: chained shots start from the real last frame, subtitles follow measured clip lengths, and a clip whose native audio cannot be removed no longer enters a film that has TTS.
- **F4, motion gate 2.1.0-p0**: samples the whole shot and catches black pictures, partial freezes and static pictures under particles. A declared slow camera move becomes a warning for the reviewer. The same move without a declaration is still refused.
- **F5, retries by cause**: configuration errors stop without a retry, memory and timeout errors step down, frozen pictures change the seed, and gate disputes go to a person.
- **F6, technical and human review are separate**: a technical failure cannot be outweighed by high scores. Each film comes with a continuity strip and a blank review sheet, and stays `TECH_PASSED_PENDING_HUMAN` until a person has reviewed it.
- **Delivered clips are found again**: `delivery_manifest.json` named clips as `clips/001_s01.mp4` although the bundle stores them beside the manifest. The documented `motion_gate.py --manifest` command therefore failed on every film from `director.py --render`. The manifest now names the files as delivered, and the bundle can be moved. Bundles made earlier keep the old names; run the same `--render` command again to publish a new one from the approved clips.

**Known limitation**: ComfyUI rendering has not passed a real-machine acceptance. See the [test report](tests/TEST_REPORT.md).

## V1

- **Director Core & Storyboard Continuity**: Portable director board with replay, 180-degree scene geography, character lock, timed cuts, weighted QC, shot validation, project resume, immutable atomic builds (`staging_dir` / `commit_bundle_dir`), local FFmpeg assembly, audio mixing, subtitle fallback, and six deterministic benchmark cases.
- **Autonomous Local Capability Discovery (`scripts/probe_env.py`)**: Zero-dependency prober detecting NVIDIA/AMD GPUs, multi-environment PyTorch (CUDA/HIP/ROCm), loopback ComfyUI (`127.0.0.1:8188`) live `/object_info` models & `/system_stats` VRAM, local open-source weights, Blender headless CLI, WSL2/Docker, FFmpeg, verified hardware encoders (1-frame null-output smoke test), OS-native TTS, local Chrome/Edge browsers, HyperFrames CLI, and hardware-matched `minimal_run_plans`.
- **Zero-MCP End-to-End Engine Orchestration (`scripts/core/orchestrator.py`, `scripts/director.py --render <DIR>`)**: Directly dispatches local ComfyUI (`M3_NEURAL_VIDEO`, supporting both pure-T2V `wan22_t2v_5b` and I2V `wan22_ti2v_5b` / `ltx23_i2v` with automatic `UnetLoaderGGUF` + CLIP/VAE adaptation), Blender (`M2_3D_RENDER`), and HyperFrames (`graphic` intent only), with hardware-adaptive resolution/FPS/steps/`max_frames` (`4n+1`) retry ladders, VRAM-tiered AMD/NVIDIA launch flags, strict `requires_gguf` / `NEEDS_GGUF_MODEL` preflight for <14GB GPUs, honest `actual_duration_s` and `duration_shortfall_s` reporting, conservative `--auto-start-comfyui` opt-in, and zero silent degradation to static slideshows.
- **Dual-Layer Pixel Motion Gate (`scripts/core/motion_gate.py`)**: Pure-stdlib + FFmpeg/FFprobe verifier rejecting static slideshows (`REJECT_STATIC_SLIDESHOW`), particle/rain overlays over static images (`REJECT_PARTICLE_OVER_STATIC`), and Ken Burns pan/zoom (`REJECT_KEN_BURNS_PAN_ZOOM`), with fail-closed user notices when FFmpeg or video files are missing/unreadable and a strict >=70% real-motion film guard for explicitly justified `detail`/`establishing` low-motion shots.
- **Zero-Cost Native Media Guides, Templates & Field Encyclopedia**: Includes Windows/macOS native media guide (`references/os-native-media-guide.md`), script-to-Blender guide & GLB/FBX/PNG-sequence template (`references/blender-script-to-scene-guide.md`, `assets/workflows/blender_shot_template.py`), WebGL/HyperFrames guide & adapter (`references/webgl-hyperframes-guide.md`, `scripts/adapters/hyperframes_adapter.py`), reality grounding gate (`references/reality-grounding-gate.md`), and the ONYX V1 AI filmmaking field encyclopedia (`references/ai-filmmaking-encyclopedia.zh-TW.md`).
- **Cross-Shot Continuity, Zero-Cost Audio/SRT & 30s Hardware Budget Planner**: Supports `chain_from` last-frame-to-first-frame I2V chaining in `scripts/core/orchestrator.py`, zero-cost OS-native TTS + ducked BGM + honest `actual_duration_s` SRT subtitles in `scripts/core/audio_pipeline.py`, hardware-aware 30s shot budgeting & chained shot-splitting with optional 6–12GB NVIDIA FramePack eligibility in `scripts/core/budget_planner.py`, one-command pre-flight diagnostics in `scripts/doctor.py`, and the 11-shot 35s 9:16 acceptance script `examples/rainy_last_bus.json`.
- **Real-Machine Hardening, External Integration Guide & Cross-Platform Test Suite**: Fixed Windows hardware encoder smoke resolution (`256x256` for `h264_amf`), raised `probe_pytorch()` timeout to `25s` for cold ROCm/CUDA imports, handled the Windows Win32 `AdapterRAM` 4095 MiB 32-bit cap cleanly, added ComfyUI `/interrupt` cleanup on timeout, switched Wan 2.2 templates to `VAEDecodeTiled` with `--fp16-vae` on AMD ROCm, made mock CLI unit tests cross-platform for Windows + POSIX, and added `references/production-routes-and-integrations.md` covering cloud APIs, local ComfyUI/Blender/HyperFrames, hybrid workflows, and the master export review checklist.

### V1.0.0 source corrections (2026-12-26)

These fixes are on `main`. The version stays V1.0.0. The `v1.0.0` tag and its release files were made earlier and do not contain them.

- **Directing data reaches the engines**: shot type, camera move, action, timed beats, identity blocks, space, screen direction, dialogue and sound now go into the submitted prompt when an authored `prompt` does not already hold them. Before, `--render` sent the authored `prompt` alone, or `action` plus three fields the schema did not define. `space_forbidden_objects` goes to the negative prompt. The schema now declares every field the renderer reads.
- **References are bound or reported**: `asset_refs` and prompt tags resolve through the asset registry. A registered `first_frame` or `keyframe` is uploaded. Anything the workflow cannot take is listed in `director_binding` and in the user notice. A named file that is missing stops the run before any generation.
- **No demo picture is delivered as film**: the bundled Blender and HyperFrames templates are previz only, in `--render` and in the film motion gate. Custom Blender scripts receive the whole shot through `ONYX_SHOT_CONTEXT`. A script that renders the same pictures for different shots stops the delivery.
- **One generation counter per shot**: at most three generations across HyperFrames, ComfyUI and Blender, or fewer when `max_retries_per_shot` says so. Before, each workflow, preset and engine counted on its own.
- **One `production_intent`**: planner, renderer, splitter and motion gate share one resolver and the four schema values. Unknown values are refused. The low-motion exemption needs a declared `detail` shot.
- **Related defects**: a broken `chain_from` no longer falls back to an unrelated or missing frame; an image workflow never runs without its image; Blender clips record their measured length; splitting a long shot keeps beats, intent and chains; the bundled Blender template runs on Blender 5; one audio test that was never discovered now runs.
- **Resaved demo copies are still the demo**: a copy of the bundled Blender template with doubled carriage returns, a BOM, added comments, another layout or another docstring was taken for a custom script and delivered as film. The parsed programs are compared now. A scene that changes what the template does is still delivered.
- **Simultaneous first runs on Windows**: a losing run could report `PATH_ESCAPE` instead of `OUTPUT_EXISTS` when another run removed its empty folder during the path check. The path is now resolved to one spelling before the same containment check, which still fails closed.
