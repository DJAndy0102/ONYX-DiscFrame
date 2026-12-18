#!/usr/bin/env python3
"""End-to-End Video Production Orchestrator for ONYX DiscFrame V1.

Truly dispatches local video generation engines (ComfyUI M3 -> Blender M2) from director.py,
applies hardware-adaptive resolution/FPS/step profiles, performs automatic OOM step-down retries
and cross-engine fallback, verifies every clip with pixel-level Motion Gate v2, and assembles
the final master MP4 atomically.

Conservative background-process policy: NEVER spawns a stopped ComfyUI server unless the caller
explicitly passes auto_start_comfyui=True.
Fail-Closed policy: NEVER silently degrades to M1 static slideshows.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.parse

SCRIPT_DIR = Path(__file__).resolve().parents[1]
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import assemble
from adapters.base import ShotRequest
from adapters.blender_adapter import BlenderAdapter
from adapters.comfyui_adapter import ComfyUIAdapter, validate_loopback_url
from adapters.hyperframes_adapter import HyperFramesAdapter
from core import audio_pipeline, motion_gate
from core.atomic import commit_bundle_dir, staging_dir
from core.hardware_profiles import align_frames_4n1, build_retry_ladder, resolve_workflow_candidates
from core.paths import safe_rel_path
from core.validation import canonical_json_dumps
import probe_env


def _pick_comfy_python(comfy_dir: Path) -> str:
    for cand in (
        comfy_dir.parent / "python_embeded" / "python.exe",
        comfy_dir / "venv" / "Scripts" / "python.exe",
        comfy_dir / ".venv" / "Scripts" / "python.exe",
        comfy_dir / "venv" / "bin" / "python",
        comfy_dir / ".venv" / "bin" / "python",
    ):
        if cand.is_file():
            return str(cand)
    return sys.executable


def maybe_auto_start_comfyui(
    probe_report: dict,
    comfy_url: str,
    timeout_s: float = 45.0,
) -> tuple[subprocess.Popen | None, dict]:
    """Start an installed local ComfyUI server ONLY when explicitly requested via --auto-start-comfyui."""
    comfy = probe_report.get("comfyui") or {}
    if comfy.get("reachable"):
        return None, {"attempted": False, "reason": "already_reachable"}
    dirs = comfy.get("installed_dirs") or []
    if not dirs:
        return None, {"attempted": False, "reason": "not_installed"}

    validated = validate_loopback_url(comfy_url)
    parsed = urllib.parse.urlparse(validated)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 8188
    comfy_dir = Path(dirs[0])
    py = _pick_comfy_python(comfy_dir)
    flags = list((probe_report.get("hardware_profile") or {}).get("comfy_launch_flags") or [])
    cmd = [py, str(comfy_dir / "main.py"), "--listen", host, "--port", str(port)] + flags

    proc = subprocess.Popen(
        cmd,
        cwd=str(comfy_dir),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return None, {"attempted": True, "started": False, "reason": f"exited_rc_{proc.returncode}"}
        if probe_env._probe_comfy_endpoint(validated):
            return proc, {"attempted": True, "started": True, "cmd": cmd, "url": validated}
        time.sleep(0.5)

    try:
        proc.terminate()
    except OSError:
        pass
    return None, {"attempted": True, "started": False, "reason": "startup_timeout"}


def _extract_last_frame(video_path: Path, out_png: Path) -> bool:
    """Extract the final frame of a rendered clip via local FFmpeg for cross-shot I2V chaining."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not video_path.is_file():
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-sseof", "-0.15", "-i", str(video_path),
        "-update", "1", "-frames:v", "1", str(out_png),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=15.0)
        return r.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0
    except (OSError, subprocess.SubprocessError):
        return False


def _build_needs_gguf_error(matched_model: str | None, tier: str) -> dict:
    return {
        "code": "NEEDS_GGUF_MODEL",
        "tier": tier,
        "selected_model": matched_model,
        "required_node": "UnetLoaderGGUF (ComfyUI-GGUF)",
        "model_directory": "ComfyUI/models/unet",
        "recommended_file": "QuantStack/Wan2.2-TI2V-5B-GGUF (Q4, e.g. wan2.2-ti2v-5b-Q4_K_M.gguf)",
        "user_notice": (
            f"目前硬體檔位（{tier}）需要 GGUF 量化模型才能避免低顯存 OOM，但偵測到的模型為 "
            f"{matched_model or '預設 fp16 safetensors'}（非 .gguf），已中止送出任務。"
            "請先安裝 UnetLoaderGGUF（ComfyUI-GGUF）節點，並手動將 QuantStack/Wan2.2-TI2V-5B-GGUF 的 Q4 檔"
            "放置於 ComfyUI/models/unet 後再重新執行。"
        ),
    }


def _shot_prompt(shot: dict) -> str:
    parts = [
        shot.get("action") or "",
        shot.get("visual_prompt") or "",
        shot.get("camera_motion") or "",
        shot.get("lighting") or "",
    ]
    text = ", ".join(p.strip() for p in parts if isinstance(p, str) and p.strip())
    return text or f"{shot.get('shot_type', 'medium')} cinematic shot for {shot.get('shot_id', 'shot')}"


def render_shot_with_fallback(
    shot: dict,
    out_rel: Path,
    base_dir: Path,
    probe_report: dict,
    comfy_url: str,
    workflows_dir: Path,
    blender_script: Path | None = None,
    allow_blender_fallback: bool = True,
    comfy_poll_s: float = 0.5,
    comfy_timeout_s: float = 600.0,
    project_dir: Path | None = None,
    default_aspect: str = "16:9",
) -> dict:
    """Render a single shot through hardware-adaptive M3 ComfyUI ladder -> M2 Blender fallback.

    Verifies every produced clip with Motion Gate v2 (pixel + metadata). Never falls back to M1.
    """
    sid = str(shot["shot_id"])
    duration_s = float(shot.get("duration_s", 4.0))
    aspect = str(shot.get("aspect_ratio") or default_aspect or "16:9")
    intent = str(shot.get("production_intent") or "motion")
    prompt = _shot_prompt(shot)
    profile = probe_report.get("hardware_profile") or {}
    comfy = probe_report.get("comfyui") or {}
    blender = probe_report.get("blender") or {}
    native_media = probe_report.get("native_media") or {}
    attempts: list[dict] = []

    # Resolve optional start_frame / reference_image safely within work dir or project_dir
    ref_files: dict[str, Path] = {}
    raw_ref = shot.get("start_frame") or shot.get("reference_image")
    if not raw_ref and isinstance(shot.get("ref_files"), dict) and shot["ref_files"]:
        raw_ref = next(iter(shot["ref_files"].values()))
    if raw_ref:
        raw_str = str(raw_ref)
        resolved_src: Path | None = None
        # 1) Prefer work-dir-relative path (e.g. chain_from extracted frames)
        try:
            in_work = safe_rel_path(base_dir, raw_str)
            if in_work.is_file():
                ref_files["start_frame"] = in_work.relative_to(base_dir.resolve())
        except (ValueError, PermissionError, OSError):
            pass
        # 2) Otherwise resolve safely relative to project_dir and stage into base_dir
        if "start_frame" not in ref_files and project_dir is not None:
            try:
                in_proj = safe_rel_path(project_dir, raw_str)
                if in_proj.is_file():
                    resolved_src = in_proj
            except (ValueError, PermissionError, OSError):
                resolved_src = None
        if resolved_src is not None:
            staged_ref_rel = Path("_runtime_refs") / f"{sid}_{resolved_src.name}"
            staged_ref_abs = base_dir / staged_ref_rel
            staged_ref_abs.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(resolved_src, staged_ref_abs)
            ref_files["start_frame"] = staged_ref_rel

    # 0. Graphic/title/HUD shots -> HyperFramesAdapter when CLI is installed (never substitutes for live-action)
    hf_cli = native_media.get("hyperframes_cli") or {}
    if intent == "graphic" and hf_cli.get("installed"):
        html_src: Path | None = None
        if shot.get("html_entry"):
            root_for_html = project_dir if project_dir is not None else base_dir
            try:
                cand_html = safe_rel_path(root_for_html, str(shot["html_entry"]), allow_exts=(".html", ".htm"))
                if cand_html.is_file():
                    html_src = cand_html
            except (ValueError, PermissionError, OSError):
                html_src = None
        else:
            default_html = workflows_dir / "hyperframes_webgl_template.html"
            if default_html.is_file():
                html_src = default_html
        if html_src is not None:
            staged_html_rel = Path("_runtime_scripts") / html_src.name
            staged_html_abs = base_dir / staged_html_rel
            staged_html_abs.parent.mkdir(parents=True, exist_ok=True)
            if not staged_html_abs.exists():
                shutil.copyfile(html_src, staged_html_abs)
            hf_adapter = HyperFramesAdapter(
                base_dir=base_dir,
                composition_path=staged_html_rel,
                hyperframes_exe=hf_cli.get("path"),
            )
            req = ShotRequest(
                shot_id=sid,
                prompt=prompt,
                duration_s=duration_s,
                aspect_ratio=aspect,
                output_path=out_rel,
                seed=shot.get("seed"),
            )
            res = hf_adapter.generate(req)
            if res.ok:
                shot_record = res.to_dict()
                shot_record["production_intent"] = intent
                if shot.get("_chained_from_resolved"):
                    shot_record.setdefault("provenance", {})["chained_from"] = shot["_chained_from_resolved"]
                gate_errors, analysis = motion_gate.verify_shot_motion(
                    shot_record,
                    delivery_mode="film",
                    base_dir=base_dir,
                    require_content_check=True,
                )
                if not gate_errors:
                    attempts.append({"backend": "hyperframes", "status": "passed"})
                    shot_record["content_analysis"] = analysis
                    shot_record["attempts"] = attempts
                    shot_record["fallback_used"] = False
                    return {"ok": True, "shot": shot_record, "attempts": attempts}
                attempts.append({"backend": "hyperframes", "status": "motion_gate_rejected", "gate_errors": gate_errors})
                (base_dir / out_rel).unlink(missing_ok=True)
            else:
                attempts.append({
                    "backend": "hyperframes",
                    "status": "render_failed",
                    "error": res.error_message or res.error_code or "HYPERFRAMES_FAILED",
                })

    # 1. Try ComfyUI M3_NEURAL_VIDEO with hardware-adaptive retry ladder
    if comfy.get("reachable") and profile.get("neural_video_capable", True):
        live_models = comfy.get("live_video_models") or comfy.get("video_models") or []
        wf_candidates = resolve_workflow_candidates(
            workflows_dir, profile, live_models=live_models, has_start_image=bool(ref_files)
        )
        ladder = build_retry_ladder(profile, aspect_ratio=aspect)

        needs_gguf_profile = bool(profile.get("requires_gguf"))
        gguf_preflight_error: dict | None = None
        for wf in wf_candidates:
            matched_model = wf.get("matched_model")
            if needs_gguf_profile and not (isinstance(matched_model, str) and matched_model.lower().endswith(".gguf")):
                gguf_preflight_error = _build_needs_gguf_error(matched_model, str(profile.get("tier") or "8gb"))
                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "status": "preflight_blocked",
                    "code": "NEEDS_GGUF_MODEL",
                    "detail": gguf_preflight_error,
                })
                continue

            # Check workflow node compatibility once before running ladder
            try:
                probe_adapter = ComfyUIAdapter(
                    base_dir=base_dir,
                    server_url=comfy_url,
                    workflow_path=wf["workflow_path"],
                    schema_path=wf["schema_path"],
                    poll_interval_s=comfy_poll_s,
                    timeout_s=comfy_timeout_s,
                    override_params={"model_file": matched_model} if matched_model else None,
                )
                deps = probe_adapter.deps_check(require_gguf=needs_gguf_profile)
            except Exception as exc:
                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "status": "deps_check_error",
                    "error": str(exc),
                })
                continue

            if not deps.get("ok"):
                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "status": "skipped_missing_nodes",
                    "missing_nodes": deps.get("missing_nodes", []),
                })
                continue

            for step_cfg in ladder:
                raw_frames = int(round(duration_s * step_cfg["fps"])) + 1
                capped_frames = align_frames_4n1(raw_frames, max_frames=step_cfg.get("max_frames"))
                overrides = {
                    "width": step_cfg["width"],
                    "height": step_cfg["height"],
                    "fps": step_cfg["fps"],
                    "steps": step_cfg["steps"],
                    "frames": capped_frames,
                }
                if wf.get("matched_model"):
                    overrides["model_file"] = wf["matched_model"]
                adapter = ComfyUIAdapter(
                    base_dir=base_dir,
                    server_url=comfy_url,
                    workflow_path=wf["workflow_path"],
                    schema_path=wf["schema_path"],
                    poll_interval_s=comfy_poll_s,
                    timeout_s=comfy_timeout_s,
                    override_params=overrides,
                )
                req = ShotRequest(
                    shot_id=sid,
                    prompt=prompt,
                    duration_s=duration_s,
                    aspect_ratio=aspect,
                    output_path=out_rel,
                    ref_files=ref_files,
                    seed=shot.get("seed"),
                )
                res = adapter.generate(req)
                if not res.ok:
                    err = res.error_message or res.error_code or "COMFYUI_FAILED"
                    attempts.append({
                        "backend": "comfyui",
                        "workflow": wf["stem"],
                        "preset": step_cfg["label"],
                        "status": "render_failed",
                        "error": err,
                    })
                    # Step down resolution/steps on OOM or timeout; switch workflow on other errors
                    if "OOM" in err.upper() or "TIMEOUT" in err.upper():
                        continue
                    break

                shot_record = res.to_dict()
                shot_record["production_intent"] = intent
                if shot.get("_chained_from_resolved"):
                    shot_record.setdefault("provenance", {})["chained_from"] = shot["_chained_from_resolved"]
                if shot.get("allow_low_motion") is True:
                    shot_record["allow_low_motion"] = True
                    shot_record["low_motion_reason"] = shot.get("low_motion_reason") or ""
                gate_errors, analysis = motion_gate.verify_shot_motion(
                    shot_record,
                    delivery_mode="film",
                    base_dir=base_dir,
                    require_content_check=True,
                )
                if not gate_errors:
                    attempts.append({
                        "backend": "comfyui",
                        "workflow": wf["stem"],
                        "preset": step_cfg["label"],
                        "status": "passed",
                    })
                    shot_record["content_analysis"] = analysis
                    shot_record["attempts"] = attempts
                    shot_record["fallback_used"] = len(attempts) > 1
                    return {"ok": True, "shot": shot_record, "attempts": attempts}

                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "preset": step_cfg["label"],
                    "status": "motion_gate_rejected",
                    "gate_errors": gate_errors,
                })
                (base_dir / out_rel).unlink(missing_ok=True)
                # Content rejected as static/Ken Burns -> try next workflow/engine instead of same workflow
                break

    # 2. Fallback to Blender M2_3D_RENDER if installed & allowed
    if allow_blender_fallback and blender.get("installed"):
        script_src = blender_script or (workflows_dir / "blender_shot_template.py")
        if script_src.is_file():
            # Stage script inside base_dir so BlenderAdapter's safe_rel_path boundary stays intact
            staged_script_rel = Path("_runtime_scripts") / script_src.name
            staged_script_abs = base_dir / staged_script_rel
            staged_script_abs.parent.mkdir(parents=True, exist_ok=True)
            if not staged_script_abs.exists():
                shutil.copyfile(script_src, staged_script_abs)

            b_adapter = BlenderAdapter(
                base_dir=base_dir,
                script_path=staged_script_rel,
                blender_exe=blender.get("path"),
            )
            req = ShotRequest(
                shot_id=sid,
                prompt=prompt,
                duration_s=duration_s,
                aspect_ratio=aspect,
                output_path=out_rel,
                seed=shot.get("seed"),
            )
            res = b_adapter.generate(req)
            if res.ok:
                shot_record = res.to_dict()
                shot_record["production_intent"] = intent
                if shot.get("_chained_from_resolved"):
                    shot_record.setdefault("provenance", {})["chained_from"] = shot["_chained_from_resolved"]
                if shot.get("allow_low_motion") is True:
                    shot_record["allow_low_motion"] = True
                    shot_record["low_motion_reason"] = shot.get("low_motion_reason") or ""
                gate_errors, analysis = motion_gate.verify_shot_motion(
                    shot_record,
                    delivery_mode="film",
                    base_dir=base_dir,
                    require_content_check=True,
                )
                if not gate_errors:
                    attempts.append({"backend": "blender", "status": "passed"})
                    shot_record["content_analysis"] = analysis
                    shot_record["attempts"] = attempts
                    shot_record["fallback_used"] = len(attempts) > 1
                    return {"ok": True, "shot": shot_record, "attempts": attempts}
                attempts.append({
                    "backend": "blender",
                    "status": "motion_gate_rejected",
                    "gate_errors": gate_errors,
                })
                (base_dir / out_rel).unlink(missing_ok=True)
            else:
                attempts.append({
                    "backend": "blender",
                    "status": "render_failed",
                    "error": res.error_message or res.error_code or "BLENDER_FAILED",
                })

    if comfy.get("reachable") and profile.get("neural_video_capable", True):
        for att in attempts:
            if att.get("code") == "NEEDS_GGUF_MODEL":
                return {
                    "ok": False,
                    "shot_id": sid,
                    "code": "NEEDS_GGUF_MODEL",
                    "error_detail": att["detail"],
                    "user_notice": att["detail"]["user_notice"],
                    "attempts": attempts,
                }

    return {
        "ok": False,
        "shot_id": sid,
        "code": "ALL_VIDEO_BACKENDS_FAILED",
        "attempts": attempts,
    }


def execute_production(
    plan: dict,
    base_dir: Path,
    out_dir: Path,
    comfy_url: str = "http://127.0.0.1:8188",
    comfy_dir: str | None = None,
    auto_start_comfyui: bool = False,
    blender_script: Path | None = None,
    allow_blender_fallback: bool = True,
    selected_shots: list[str] | None = None,
    overwrite: bool = False,
    workflows_dir: Path | None = None,
    comfy_poll_s: float = 0.5,
    comfy_timeout_s: float = 600.0,
) -> dict:
    """Execute real end-to-end video production, verify every shot's pixels, and assemble master MP4."""
    wf_dir = workflows_dir or (SKILL_ROOT / "assets" / "workflows")
    probe_report = probe_env.probe_environment(comfy_url=comfy_url, comfy_dir=comfy_dir)

    spawned_proc = None
    auto_start_info = {"attempted": False, "reason": "disabled_conservative_default"}
    if auto_start_comfyui and not (probe_report.get("comfyui") or {}).get("reachable"):
        spawned_proc, auto_start_info = maybe_auto_start_comfyui(probe_report, comfy_url=comfy_url)
        if auto_start_info.get("started"):
            probe_report = probe_env.probe_environment(comfy_url=comfy_url, comfy_dir=comfy_dir)

    try:
        shots_all = plan["shots"]
        wanted_set = set(selected_shots) if selected_shots else None
        planned_targets = [s for s in shots_all if (not wanted_set or s["shot_id"] in wanted_set)]
        graphic_only_ready = (
            bool(planned_targets)
            and all((s.get("production_intent") == "graphic") for s in planned_targets)
            and bool(((probe_report.get("native_media") or {}).get("hyperframes_cli") or {}).get("installed"))
        )
        if not probe_report.get("film_ready") and not graphic_only_ready:
            comfy_installed = bool((probe_report.get("comfyui") or {}).get("installed_dirs"))
            notice = (
                "本機已安裝 ComfyUI 但目前未啟動。基於保守安全策略，預設不會自動開啟背景伺服器；"
                "請手動啟動 ComfyUI 或明確加上 --auto-start-comfyui 後重新執行。"
                if comfy_installed else
                "本機未偵測到可用的真實影片生成引擎（ComfyUI / Blender）。禁止降級為靜態圖片播放，請參考 minimal_run_plans 選擇最小運行方案。"
            )
            return {
                "ok": False,
                "status": "BLOCKED_NO_VIDEO_BACKEND",
                "user_notice": notice,
                "auto_start": auto_start_info,
                "environment_probe": probe_report,
                "minimal_run_plans": probe_report.get("minimal_run_plans", []),
            }

        shots = plan["shots"]
        if selected_shots:
            wanted = set(selected_shots)
            target_shots = [s for s in shots if s["shot_id"] in wanted]
        else:
            target_shots = list(shots)

        with staging_dir(out_dir) as work:
            clips_rel: list[str] = []
            shot_records: list[dict] = []
            completed_clips_by_id: dict[str, Path] = {}
            failures: list[dict] = []

            for idx, raw_shot in enumerate(target_shots, 1):
                shot = dict(raw_shot)
                sid = shot["shot_id"]
                rel = Path("clips") / f"{idx:03d}_{sid}.mp4"

                # Resolve optional cross-shot last-frame chaining (chain_from)
                chain_ref = shot.get("chain_from")
                if chain_ref and not (shot.get("start_frame") or shot.get("reference_image")):
                    prev_sid = (
                        shot_records[-1]["shot_id"]
                        if (str(chain_ref).lower() == "previous" and shot_records)
                        else str(chain_ref)
                    )
                    prev_clip = completed_clips_by_id.get(prev_sid)
                    if prev_clip and prev_clip.is_file():
                        frame_rel = Path("_runtime_refs") / f"{sid}_chained_from_{prev_sid}.png"
                        if _extract_last_frame(prev_clip, work / frame_rel):
                            shot["start_frame"] = str(frame_rel)
                            shot["_chained_from_resolved"] = prev_sid

                project_aspect = str((plan.get("project") or {}).get("aspect_ratio") or "16:9")
                outcome = render_shot_with_fallback(
                    shot=shot,
                    out_rel=rel,
                    base_dir=work,
                    probe_report=probe_report,
                    comfy_url=comfy_url,
                    workflows_dir=wf_dir,
                    blender_script=blender_script,
                    allow_blender_fallback=allow_blender_fallback,
                    comfy_poll_s=comfy_poll_s,
                    comfy_timeout_s=comfy_timeout_s,
                    project_dir=base_dir,
                    default_aspect=project_aspect,
                )
                if not outcome["ok"]:
                    failures.append(outcome)
                    continue
                shot_records.append(outcome["shot"])
                clip_rel_str = str(outcome["shot"]["output_path"])
                clips_rel.append(clip_rel_str)
                completed_clips_by_id[sid] = work / clip_rel_str

            if failures:
                gguf_fail = next((f for f in failures if f.get("code") == "NEEDS_GGUF_MODEL"), None)
                if gguf_fail:
                    return {
                        "ok": False,
                        "status": "NEEDS_GGUF_MODEL",
                        "code": "NEEDS_GGUF_MODEL",
                        "error_detail": gguf_fail.get("error_detail"),
                        "user_notice": gguf_fail.get("user_notice"),
                        "failures": failures,
                        "completed_shots": shot_records,
                        "auto_start": auto_start_info,
                        "environment_probe": probe_report,
                        "minimal_run_plans": probe_report.get("minimal_run_plans", []),
                    }
                return {
                    "ok": False,
                    "status": "PRODUCTION_FAILED",
                    "user_notice": (
                        f"共有 {len(failures)} 個鏡頭未能通過真實影片引擎生成與像素動態驗收；"
                        "已中止交付，不會以靜態圖片冒充成片。"
                    ),
                    "failures": failures,
                    "completed_shots": shot_records,
                    "auto_start": auto_start_info,
                    "environment_probe": probe_report,
                    "minimal_run_plans": probe_report.get("minimal_run_plans", []),
                }

            # Full-delivery dual-layer Motion Gate v2 verification
            delivery_payload = {
                "producer": "director",
                "delivery_mode": "film",
                "hardware_profile": probe_report.get("hardware_profile"),
                "shots": shot_records,
            }
            gate_report = motion_gate.verify_delivery(
                delivery_payload,
                delivery_mode="film",
                base_dir=work,
                require_content_check=True,
            )
            if not gate_report["passed"]:
                return {
                    "ok": False,
                    "status": gate_report["status"],
                    "user_notice": " ".join(gate_report.get("user_notices") or ["Motion Gate v2 退件。"]),
                    "motion_gate": gate_report,
                    "auto_start": auto_start_info,
                    "environment_probe": probe_report,
                }

            # Prepare zero-cost OS-native TTS tracks, ducked BGM, and honest SRT subtitles
            raw_bgm = plan.get("bgm_path")
            bgm_file = None
            if isinstance(raw_bgm, str) and raw_bgm.strip():
                try:
                    cand_bgm = safe_rel_path(base_dir, raw_bgm, allow_exts=(".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"))
                    if cand_bgm.is_file():
                        bgm_file = cand_bgm
                except (ValueError, PermissionError, OSError):
                    bgm_file = None
            audio_tracks, srt_path, audio_summary = audio_pipeline.prepare_audio_tracks(
                target_shots, shot_records, work, bgm_path=bgm_file
            )

            # Assemble master film via assemble.py
            clip_paths = [work / c for c in clips_rel]
            master_mp4 = work / "film_master.mp4"
            assemble.assemble(clip_paths, master_mp4, tracks=audio_tracks, original_gain=1.0, reencode=True, overwrite=True)

            total_requested_s = round(sum(float(s.get("duration_s", 4.0)) for s in target_shots), 4)
            total_actual_s = round(sum(float(r.get("actual_duration_s", 0.0)) for r in shot_records), 4)
            duration_shortfall_s = round(max(0.0, total_requested_s - total_actual_s), 3)
            any_degraded = bool(duration_shortfall_s > 0 or any(r.get("degraded") for r in shot_records))
            duration_notice = (
                f"注意：受限於顯存幀數上限，成片總時長為 {total_actual_s:.2f}s，較原要求 {total_requested_s:.2f}s 短少 {duration_shortfall_s:.2f}s。"
                if duration_shortfall_s > 0 else None
            )

            delivery_payload["motion_gate"] = gate_report
            delivery_payload["audio_summary"] = audio_summary
            delivery_payload["master_output"] = "film_master.mp4"
            if srt_path:
                delivery_payload["subtitles_output"] = srt_path.name
            delivery_payload["requested_total_duration_s"] = total_requested_s
            delivery_payload["actual_total_duration_s"] = total_actual_s
            delivery_payload["duration_shortfall_s"] = duration_shortfall_s
            if duration_notice:
                delivery_payload["duration_notice"] = duration_notice
            manifest_path = work / "delivery_manifest.json"
            manifest_path.write_bytes(canonical_json_dumps(delivery_payload).encode("utf-8"))

            artifacts = [master_mp4, manifest_path] + ([srt_path] if srt_path else []) + clip_paths
            record = commit_bundle_dir(
                work,
                out_dir,
                artifacts,
                {
                    "producer": "director",
                    "render_level": "FILM_MASTER",
                    "degraded": any_degraded,
                    "duration_shortfall_s": duration_shortfall_s,
                    "motion_gate_status": gate_report["status"],
                    "hardware_tier": (probe_report.get("hardware_profile") or {}).get("tier"),
                    "shot_count": len(shot_records),
                },
                overwrite=overwrite,
            )

        result = {
            "ok": True,
            "status": "FILM_DELIVERED",
            "delivery": record,
            "motion_gate": gate_report,
            "hardware_profile": probe_report.get("hardware_profile"),
            "auto_start": auto_start_info,
            "duration_shortfall_s": duration_shortfall_s,
            "files": {
                Path(a["path"]).name: (out_dir / a["path"]).relative_to(base_dir).as_posix()
                for a in record["artifacts"]
            },
        }
        if duration_notice:
            result["user_notice"] = duration_notice
        return result
    finally:
        if spawned_proc is not None:
            try:
                spawned_proc.terminate()
            except OSError:
                pass
