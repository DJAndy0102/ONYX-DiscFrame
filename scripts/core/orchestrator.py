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
from core import audio_pipeline, motion_gate, shot_binding
from core.atomic import commit_bundle_dir, staging_dir
from core.hardware_profiles import align_frames_4n1, build_retry_ladder, resolve_workflow_candidates
from core.paths import safe_rel_path
from core.validation import canonical_json_dumps
import probe_env

BUNDLED_BLENDER_TEMPLATE = SKILL_ROOT / "assets" / "workflows" / "blender_shot_template.py"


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


# Refusals BaseAdapter makes before an engine is called. They cost nothing, so they do not
# use up a generation; every other call to an engine does, whether or not it succeeds.
_NOT_DISPATCHED = {
    "UNSUPPORTED_ASPECT", "DURATION_OUT_OF_RANGE", "COST_UNKNOWN", "BUDGET_GATE_BLOCKED",
    "OUTPUT_EXISTS", "INVALID_REQUEST",
}


class _ShotBudget:
    """One generation counter per shot, shared by HyperFrames, ComfyUI and Blender."""

    def __init__(self, cap: int):
        self.cap = cap
        self.used = 0

    def left(self, reserve: int = 0) -> int:
        return max(0, self.cap - reserve - self.used)

    def generate(self, adapter, req):
        res = adapter.generate(req)
        if res.error_code not in _NOT_DISPATCHED:
            self.used += 1
        return res


def _workflow_image_support(schema_path: Path) -> tuple[bool, bool]:
    """Return (accepts an image, cannot run without one) for a ComfyUI workflow schema."""
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True, False  # Let deps_check report the broken file.
    accepts = "image" in (schema.get("parameters") or {})
    return accepts, accepts and schema.get("requires_image") is not False


def _find_html(shot: dict, root: Path) -> Path | None:
    """Resolve a graphic shot's own composition inside the project, or None."""
    try:
        path = safe_rel_path(root, str(shot["html_entry"]), allow_exts=(".html", ".htm"))
        return path if path.is_file() else None
    except (ValueError, OSError):
        return None


def _html_failure(sid: str) -> dict:
    return {
        "ok": False, "shot_id": sid, "code": "HTML_ENTRY_NOT_FOUND", "attempts": [],
        "user_notice": f"鏡頭 {sid} 指定的 html_entry 找不到或路徑不允許，已停止生成，不會改用其他畫面頂替。",
    }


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
    asset_registry: list | None = None,
    max_generations: int = shot_binding.HARD_GENERATION_CAP,
    allow_demo_templates: bool = True,
) -> dict:
    """Render a single shot through hardware-adaptive M3 ComfyUI ladder -> M2 Blender fallback.

    Verifies every produced clip with Motion Gate v2 (pixel + metadata). Never falls back to M1.
    At most `max_generations` engine calls are made for the shot, whichever engines they go to.
    The bundled Blender scene and HyperFrames page are demos that do not stage the shot: their
    clips are marked `previz_only`, and `execute_production` turns them off altogether.
    """
    sid = str(shot["shot_id"])
    duration_s = float(shot.get("duration_s", 4.0))
    aspect = str(shot.get("aspect_ratio") or default_aspect or "16:9")
    intent = shot_binding.resolve_intent(shot)
    prompt, carried = shot_binding.compose_prompt(shot)
    profile = probe_report.get("hardware_profile") or {}
    comfy = probe_report.get("comfyui") or {}
    blender = probe_report.get("blender") or {}
    native_media = probe_report.get("native_media") or {}
    attempts: list[dict] = []
    budget = _ShotBudget(max(1, min(shot_binding.HARD_GENERATION_CAP, int(max_generations))))

    def failed(code: str, **extra) -> dict:
        return {"ok": False, "shot_id": sid, "code": code, "attempts": attempts,
                "generations_used": budget.used, "generation_cap": budget.cap, **extra}

    refs = shot_binding.resolve_references(
        shot, asset_registry, base_dir, project_dir, stem=out_rel.stem
    )
    if refs["error"]:
        # An explicitly chosen first frame is a decision. Never swap it for text-to-video.
        return failed(refs["error"], user_notice=(
            f"鏡頭 {sid} 指定的起始影格找不到或路徑不允許，已停止生成，不會改用純文字生成頂替。"
        ))
    ref_files = {"start_frame": refs["start_frame"]} if refs["start_frame"] else {}
    context = shot_binding.shot_context(shot, intent, aspect, prompt, refs, base_dir)
    negative = shot_binding.negative_terms(shot)

    def request() -> ShotRequest:
        return ShotRequest(
            shot_id=sid,
            prompt=prompt,
            duration_s=duration_s,
            aspect_ratio=aspect,
            output_path=out_rel,
            asset_refs=tuple(refs["declared"]),
            ref_files=ref_files,
            dialogue=str(shot.get("dialogue") or ""),
            sound_design=shot.get("sound_design") or {},
            seed=shot.get("seed"),
            shot_context=context,
        )

    def accept(res, entry: dict, previz_only: bool = False) -> dict | None:
        """Record a finished clip, run Motion Gate, and return the shot outcome if it passes."""
        backend = entry["backend"]
        if not res.ok:
            attempts.append({**entry, "status": "render_failed",
                             "error": res.error_message or res.error_code or f"{backend.upper()}_FAILED"})
            # A half-written file would make the next engine fail with OUTPUT_EXISTS.
            if res.error_code != "OUTPUT_EXISTS":
                (base_dir / out_rel).unlink(missing_ok=True)
            return None
        record = res.to_dict()
        record["production_intent"] = intent
        provenance = record.setdefault("provenance", {})
        if shot.get("_chained_from_resolved"):
            provenance["chained_from"] = shot["_chained_from_resolved"]
        if previz_only:
            provenance["previz_only"] = True
        elif backend == "blender":
            provenance["script_source"] = "operator"  # Whether it stages the shot is not verified.
        if backend != "comfyui":
            # Script engines report the length they were asked for. Record what is on disk.
            stream, _ = motion_gate._probe_video_stream(base_dir / out_rel)
            if stream and stream.get("duration_s"):
                record["actual_duration_s"] = round(stream["duration_s"], 4)
                record["resolution"] = f"{stream['width']}x{stream['height']}"
                if stream["duration_s"] < duration_s - 0.1:
                    record["degraded"] = True
        if shot.get("allow_low_motion") is True and shot.get("production_intent") == "detail":
            record["allow_low_motion"] = True
            record["low_motion_reason"] = shot.get("low_motion_reason") or ""
        image_sent = backend == "comfyui" and bool(ref_files)
        record["director_binding"] = {
            "prompt": prompt,
            "prompt_fields": carried,
            "negative_terms": negative if backend == "comfyui" else "",
            "references": shot_binding.reference_report(refs, backend, image_sent),
            "timed_beats_beyond_clip": shot_binding.beats_beyond(shot, record.get("actual_duration_s")),
        }
        gate_errors, analysis = motion_gate.verify_shot_motion(
            record, delivery_mode="film", base_dir=base_dir, require_content_check=True,
        )
        if gate_errors:
            attempts.append({**entry, "status": "motion_gate_rejected", "gate_errors": gate_errors})
            (base_dir / out_rel).unlink(missing_ok=True)
            return None
        attempts.append({**entry, "status": "passed"})
        record["content_analysis"] = analysis
        record["attempts"] = attempts
        record["fallback_used"] = len(attempts) > 1
        record["generations_used"] = budget.used
        return {"ok": True, "shot": record, "attempts": attempts}

    # 0. Graphic/title/HUD shots -> HyperFramesAdapter when CLI is installed (never substitutes for live-action)
    hf_cli = native_media.get("hyperframes_cli") or {}
    if intent == "graphic" and shot.get("html_entry") and not hf_cli.get("installed"):
        attempts.append({"backend": "hyperframes", "status": "skipped_not_installed"})
    if intent == "graphic" and hf_cli.get("installed"):
        default_html = workflows_dir / "hyperframes_webgl_template.html"
        html_src: Path | None = None
        if shot.get("html_entry"):
            html_src = _find_html(shot, project_dir if project_dir is not None else base_dir)
            if html_src is None:
                return failed("HTML_ENTRY_NOT_FOUND", user_notice=_html_failure(sid)["user_notice"])
        elif default_html.is_file():
            html_src = default_html
        demo_html = html_src is not None and shot_binding.is_same_text(html_src, default_html)
        if demo_html and not allow_demo_templates:
            attempts.append({"backend": "hyperframes", "status": "skipped_demo_template",
                             "code": "PREVIZ_TEMPLATE_NOT_FILM"})
        elif html_src is not None:
            # One folder per shot: two shots may use different files that share a name.
            staged_html_rel = Path("_runtime_scripts") / out_rel.stem / html_src.name
            staged_html_abs = base_dir / staged_html_rel
            staged_html_abs.parent.mkdir(parents=True, exist_ok=True)
            staged_html_abs.write_bytes(shot_binding.inject_html_context(
                html_src.read_bytes().decode("utf-8", errors="surrogateescape"), context
            ).encode("utf-8", errors="surrogateescape"))
            hf_adapter = HyperFramesAdapter(
                base_dir=base_dir,
                composition_path=staged_html_rel,
                hyperframes_exe=hf_cli.get("path"),
            )
            done = accept(budget.generate(hf_adapter, request()), {"backend": "hyperframes"}, previz_only=demo_html)
            if done:
                return done

    demo_blender = workflows_dir / "blender_shot_template.py"
    script_src = blender_script or demo_blender
    blender_ready = bool(allow_blender_fallback and blender.get("installed") and script_src.is_file())
    blender_is_demo = blender_ready and any(
        shot_binding.is_same_script(script_src, t) for t in (demo_blender, BUNDLED_BLENDER_TEMPLATE)
    )
    # Hold one generation back only for a Blender script that can really deliver this film.
    reserve = 1 if blender_ready and not blender_is_demo and budget.cap > 1 else 0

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
            if not budget.left(reserve):
                break
            accepts_image, needs_image = _workflow_image_support(wf["schema_path"])
            if ref_files and not accepts_image:
                attempts.append({"backend": "comfyui", "workflow": wf["stem"],
                                 "status": "skipped_no_image_input"})
                continue
            if needs_image and not ref_files:
                # It would animate whatever start_frame.png the server happens to hold.
                attempts.append({"backend": "comfyui", "workflow": wf["stem"],
                                 "status": "skipped_needs_start_frame"})
                continue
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
                if not budget.left(reserve):
                    break
                raw_frames = int(round(duration_s * step_cfg["fps"])) + 1
                capped_frames = align_frames_4n1(raw_frames, max_frames=step_cfg.get("max_frames"))
                overrides = {
                    "width": step_cfg["width"],
                    "height": step_cfg["height"],
                    "fps": step_cfg["fps"],
                    "steps": step_cfg["steps"],
                    "frames": capped_frames,
                    "negative_prompt_extra": negative,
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
                res = budget.generate(adapter, request())
                done = accept(res, {"backend": "comfyui", "workflow": wf["stem"], "preset": step_cfg["label"]})
                if done:
                    return done
                # Step down resolution/steps on OOM or timeout; switch workflow on any other error,
                # and on a static/Ken Burns rejection, which a smaller size would only repeat.
                err = "" if res.ok else (res.error_message or res.error_code or "").upper()
                if "OOM" in err or "TIMEOUT" in err:
                    continue
                break

    # 2. Fallback to Blender M2_3D_RENDER if installed & allowed
    if blender_ready and blender_is_demo and not allow_demo_templates:
        attempts.append({"backend": "blender", "status": "skipped_demo_template",
                         "code": "PREVIZ_TEMPLATE_NOT_FILM"})
    elif blender_ready and budget.left():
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
        done = accept(budget.generate(b_adapter, request()), {"backend": "blender"}, previz_only=blender_is_demo)
        if done:
            return done

    # Missing weights are the reason only when no local model could be asked at all.
    model_ran = any(a["backend"] == "comfyui" and a["status"] in ("render_failed", "motion_gate_rejected") for a in attempts)
    for att in attempts:
        if att.get("code") == "NEEDS_GGUF_MODEL" and not model_ran:
            return failed("NEEDS_GGUF_MODEL", error_detail=att["detail"], user_notice=att["detail"]["user_notice"])

    if any(a.get("code") == "PREVIZ_TEMPLATE_NOT_FILM" for a in attempts):
        return failed("PREVIZ_TEMPLATE_NOT_FILM", user_notice=(
            f"鏡頭 {sid} 只剩內建示範畫面可用。示範畫面與劇本無關，不能當成片交付；"
            "請用 --blender-script 指定此片的場景腳本，或為圖文鏡頭設定 html_entry。"
        ))
    if not budget.left():
        return failed("GENERATION_CAP_REACHED", user_notice=(
            f"鏡頭 {sid} 已用完 {budget.cap} 次生成上限（所有引擎合計），已停止重試。"
        ))
    return failed("ALL_VIDEO_BACKENDS_FAILED")


def _chain_source(shots: list[dict], index: int) -> str | None:
    """Return the shot id this shot continues from, or None when it does not chain."""
    shot = shots[index]
    ref = shot.get("chain_from")
    if not ref or shot.get("start_frame") or shot.get("reference_image"):
        return None
    if str(ref).lower() == "previous":
        return str(shots[index - 1]["shot_id"]) if index else "previous"
    return str(ref)


def _chain_failure(sid: str, source: str) -> dict:
    return {
        "ok": False, "shot_id": sid, "code": "CHAIN_SOURCE_UNAVAILABLE", "chain_from": source,
        "attempts": [],
        "user_notice": f"鏡頭 {sid} 要承接 {source} 的最後一格，但沒有可用的來源畫面，已停止生成該鏡頭。",
    }


def _preflight_shots(shots: list[dict], asset_registry: list, work: Path, project_dir: Path) -> list[dict]:
    """Find shots that cannot be rendered as written before any generation is spent."""
    failures = []
    earlier: set[str] = set()
    for index, shot in enumerate(shots):
        sid = str(shot["shot_id"])
        source = _chain_source(shots, index)
        if source and source not in earlier:
            failures.append(_chain_failure(sid, source))
        refs = shot_binding.resolve_references(shot, asset_registry, work, project_dir, stem=f"{index + 1:03d}_{sid}")
        if refs["error"]:
            failures.append({
                "ok": False, "shot_id": sid, "code": refs["error"], "attempts": [],
                "user_notice": f"鏡頭 {sid} 指定的起始影格找不到或路徑不允許，已停止生成，不會改用純文字生成頂替。",
            })
        if shot_binding.resolve_intent(shot) == "graphic" and shot.get("html_entry"):
            if _find_html(shot, project_dir) is None:
                failures.append(_html_failure(sid))
        earlier.add(sid)
    return failures


def _identical_blender_clips(records: list[dict], work: Path) -> list[str]:
    """Shots whose Blender picture is frame-for-frame the same: the script did not read the shot."""
    by_picture: dict[str, list[str]] = {}
    for record in records:
        if (record.get("provenance") or {}).get("backend") != "blender_headless_cli":
            continue
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe",
             "-i", str(work / record["output_path"]), "-map", "0:v:0", "-f", "md5", "-"],
            capture_output=True, text=True, timeout=120.0,
        )
        if r.returncode == 0 and r.stdout.strip():
            by_picture.setdefault(r.stdout.strip(), []).append(record["shot_id"])
    return [sid for ids in by_picture.values() if len(ids) > 1 for sid in ids]


def _binding_notice(records: list[dict]) -> str | None:
    """Tell the user which directions the finished clips could not carry."""
    bindings = [(r["shot_id"], r.get("director_binding") or {}) for r in records]
    refs = [sid for sid, b in bindings if not (b.get("references") or {}).get("complete", True)]
    beats = [sid for sid, b in bindings if b.get("timed_beats_beyond_clip")]
    parts = []
    if refs:
        parts.append(f"鏡頭 {'、'.join(refs)} 的部分參考素材沒有真正送進引擎，角色或場景只靠文字描述維持。")
    if beats:
        parts.append(f"鏡頭 {'、'.join(beats)} 的成片比分鏡短，後段動作節拍沒有拍到。")
    return "注意：" + "".join(parts) if parts else None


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
            and all(shot_binding.resolve_intent(s) == "graphic" for s in planned_targets)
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

        target_shots = planned_targets
        project = plan.get("project") or {}
        project_aspect = str(project.get("aspect_ratio") or "16:9")
        max_generations = shot_binding.generation_cap(project)
        asset_registry = plan.get("asset_registry") or []

        with staging_dir(out_dir) as work:
            clips_rel: list[str] = []
            shot_records: list[dict] = []
            completed_clips_by_id: dict[str, Path] = {}
            failures: list[dict] = _preflight_shots(target_shots, asset_registry, work, base_dir)

            for idx, raw_shot in enumerate([] if failures else target_shots, 1):
                shot = dict(raw_shot)
                sid = shot["shot_id"]
                rel = Path("clips") / f"{idx:03d}_{sid}.mp4"

                # Resolve optional cross-shot last-frame chaining (chain_from)
                prev_sid = _chain_source(target_shots, idx - 1)
                if prev_sid:
                    prev_clip = completed_clips_by_id.get(prev_sid)
                    frame_rel = Path("_runtime_refs") / f"{sid}_chained_from_{prev_sid}.png"
                    if prev_clip is None or not _extract_last_frame(prev_clip, work / frame_rel):
                        # Continuity was asked for. Rendering without it would be a different shot.
                        failures.append(_chain_failure(sid, prev_sid))
                        continue
                    shot["start_frame"] = frame_rel.as_posix()
                    shot["_chained_from_resolved"] = prev_sid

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
                    asset_registry=asset_registry,
                    max_generations=max_generations,
                    allow_demo_templates=False,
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
                demo_only = all(f.get("code") == "PREVIZ_TEMPLATE_NOT_FILM" for f in failures)
                reasons = list(dict.fromkeys(f["user_notice"] for f in failures if f.get("user_notice")))
                return {
                    "ok": False,
                    "status": "PREVIZ_TEMPLATE_NOT_FILM" if demo_only else "PRODUCTION_FAILED",
                    "user_notice": " ".join([
                        f"共有 {len(failures)} 個鏡頭未能通過真實影片引擎生成與像素動態驗收；"
                        "已中止交付，不會以靜態圖片或示範畫面冒充成片。",
                        *reasons[:3],
                    ]),
                    "failures": failures,
                    "completed_shots": shot_records,
                    "auto_start": auto_start_info,
                    "environment_probe": probe_report,
                    "minimal_run_plans": probe_report.get("minimal_run_plans", []),
                }

            copies = _identical_blender_clips(shot_records, work)
            if copies:
                return {
                    "ok": False,
                    "status": "BLENDER_SCRIPT_IGNORES_SHOT",
                    "identical_shots": copies,
                    "user_notice": (
                        f"Blender 腳本替鏡頭 {'、'.join(copies)} 產出完全相同的畫面，表示腳本沒有讀取分鏡內容；"
                        "已中止交付。腳本可從環境變數 ONYX_SHOT_CONTEXT 指向的 JSON 取得每一鏡資料。"
                    ),
                    "completed_shots": shot_records,
                    "auto_start": auto_start_info,
                    "environment_probe": probe_report,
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
            binding_notice = _binding_notice(shot_records)
            if binding_notice:
                delivery_payload["binding_notice"] = binding_notice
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
        notices = [n for n in (duration_notice, binding_notice) if n]
        if notices:
            result["user_notice"] = " ".join(notices)
        return result
    finally:
        if spawned_proc is not None:
            try:
                spawned_proc.terminate()
            except OSError:
                pass
