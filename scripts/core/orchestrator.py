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
import copy
import hashlib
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
from core.hardware_profiles import (
    align_frames_4n1,
    align_frames_step,
    align_size_multiple,
    build_retry_ladder,
    detect_model_format,
    is_model_format_accepted,
    resolve_workflow_candidates,
)
from core.paths import is_file_stem, safe_rel_path, shot_file
from core.tools import find_tool, require_tool
from core.validation import canonical_json_dumps, sha256_canonical
import probe_env
import qc_score

BUNDLED_BLENDER_TEMPLATE = SKILL_ROOT / "assets" / "workflows" / "blender_shot_template.py"
DELIVERY_MANIFEST_STATUSES = qc_score.DELIVERY_STATUSES


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_five_dim_hash(
    shot_spec: dict,
    workflow_and_model: dict,
    bound_assets: dict,
    render_params: dict,
    motion_gate_version: str | None = None,
) -> dict:
    """Compute 5-dimensional composite SHA-256 for approved-clip cache validation (F1)."""
    gv = motion_gate_version if motion_gate_version is not None else motion_gate.MOTION_GATE_VERSION
    dims = {
        "shot_spec": sha256_canonical(shot_spec),
        "workflow_and_model": sha256_canonical(workflow_and_model),
        "bound_assets": sha256_canonical(bound_assets),
        "render_params": sha256_canonical(render_params),
        "motion_gate_version": sha256_canonical({"motion_gate_version": gv}),
    }
    return {
        "composite_sha256": sha256_canonical(dims),
        "dimensions": dims,
        "motion_gate_version": gv,
    }


def _canonical_shot_spec(shot: dict, default_aspect: str) -> dict:
    clean = {k: v for k, v in shot.items() if not str(k).startswith("_")}
    clean["_effective_aspect_ratio"] = str(shot.get("aspect_ratio") or default_aspect or "16:9")
    return clean


def _bound_asset_hashes(refs: dict, base_dir: Path) -> dict:
    hashes: dict[str, str] = {}
    if refs.get("start_frame"):
        p = base_dir / refs["start_frame"]
        if p.is_file():
            hashes["start_frame"] = _file_sha256(p)
    for aid, rel_p in sorted((refs.get("files") or {}).items()):
        p = base_dir / rel_p
        if p.is_file():
            hashes[f"asset:{aid}"] = _file_sha256(p)
    return hashes


def _comfy_base_seed(shot: dict, prompt: str) -> int:
    if shot.get("seed") is not None:
        return int(shot["seed"])
    key = f"{shot['shot_id']}:{prompt}".encode("utf-8")
    return int(hashlib.sha256(key).hexdigest()[:8], 16) % (2**31 - 1)


def _build_candidate_five_dim_hashes(
    shot: dict,
    refs: dict,
    base_dir: Path,
    probe_report: dict,
    workflows_dir: Path,
    blender_script: Path | None,
    allow_blender_fallback: bool,
    default_aspect: str,
    allow_demo_templates: bool,
    generation_cap: int = shot_binding.HARD_GENERATION_CAP,
) -> dict[str, dict]:
    """Return {composite_sha256: five_dim_bundle} for all valid execution configs of this shot."""
    duration_s = float(shot.get("duration_s", 4.0))
    aspect = str(shot.get("aspect_ratio") or default_aspect or "16:9")
    intent = shot_binding.resolve_intent(shot)
    shot_spec = _canonical_shot_spec(shot, default_aspect)
    asset_hashes = _bound_asset_hashes(refs, base_dir)
    ref_files = {"start_frame": refs["start_frame"]} if refs.get("start_frame") else {}
    seed_val = shot.get("seed")
    out: dict[str, dict] = {}

    native_media = probe_report.get("native_media") or {}
    hf_cli = native_media.get("hyperframes_cli") or {}
    if intent == "graphic" and hf_cli.get("installed"):
        default_html = workflows_dir / "hyperframes_webgl_template.html"
        html_src = None
        if shot.get("html_entry"):
            html_src = _find_html(shot, base_dir)
        elif default_html.is_file():
            html_src = default_html
        if html_src and html_src.is_file():
            demo_html = shot_binding.is_same_text(html_src, default_html)
            if not (demo_html and not allow_demo_templates):
                fd = compute_five_dim_hash(
                    shot_spec=shot_spec,
                    workflow_and_model={"backend": "hyperframes", "html_sha256": _file_sha256(html_src)},
                    bound_assets=asset_hashes,
                    render_params={"width": 0, "height": 0, "fps": 0, "steps": 0, "frames": 0, "seed": seed_val},
                )
                out[fd["composite_sha256"]] = fd

    profile = probe_report.get("hardware_profile") or {}
    comfy = probe_report.get("comfyui") or {}
    if comfy.get("reachable") and profile.get("neural_video_capable", True):
        prompt, _ = shot_binding.compose_prompt(shot)
        base_seed = _comfy_base_seed(shot, prompt)
        live_models = comfy.get("live_video_models") or comfy.get("video_models") or []
        wf_candidates = resolve_workflow_candidates(
            workflows_dir, profile, live_models=live_models, has_start_image=bool(ref_files)
        )
        for wf in wf_candidates:
            accepts_image, needs_image = _workflow_image_support(wf["schema_path"])
            if (ref_files and not accepts_image) or (needs_image and not ref_files):
                continue
            if not wf.get("matched_model"):
                continue
            wf_sc = wf.get("schema") or {}
            wf_frame_step = int(wf_sc.get("frame_step") or 4)
            wf_size_mult = int(wf_sc.get("size_multiple") or 16)
            ladder = build_retry_ladder(
                profile, aspect_ratio=aspect, frame_step=wf_frame_step, size_multiple=wf_size_mult
            )
            wf_sha = _file_sha256(wf["workflow_path"])
            sc_sha = _file_sha256(wf["schema_path"])
            model_id = str(wf.get("matched_model") or "")
            for step_cfg in ladder:
                raw_frames = int(round(duration_s * step_cfg["fps"])) + 1
                capped_frames = align_frames_step(
                    raw_frames, frame_step=wf_frame_step, max_frames=step_cfg.get("max_frames")
                )
                w_aligned, h_aligned = align_size_multiple(
                    step_cfg["width"], step_cfg["height"], multiple=wf_size_mult
                )
                for seed in range(base_seed, base_seed + generation_cap):
                    fd = compute_five_dim_hash(
                        shot_spec=shot_spec,
                        workflow_and_model={
                            "backend": "comfyui",
                            "workflow": wf["workflow_path"].name,
                            "workflow_sha256": wf_sha,
                            "schema_sha256": sc_sha,
                            "model_name": model_id,
                        },
                        bound_assets=asset_hashes,
                        render_params={
                            "width": w_aligned,
                            "height": h_aligned,
                            "fps": step_cfg["fps"],
                            "steps": step_cfg["steps"],
                            "frames": capped_frames,
                            "seed": seed,
                        },
                    )
                    out[fd["composite_sha256"]] = fd

    blender = probe_report.get("blender") or {}
    demo_blender = workflows_dir / "blender_shot_template.py"
    script_src = blender_script or demo_blender
    blender_ready = bool(allow_blender_fallback and blender.get("installed") and script_src.is_file())
    if blender_ready:
        blender_is_demo = any(
            shot_binding.is_same_script(script_src, t) for t in (demo_blender, BUNDLED_BLENDER_TEMPLATE)
        )
        if not (blender_is_demo and not allow_demo_templates):
            fd = compute_five_dim_hash(
                shot_spec=shot_spec,
                workflow_and_model={"backend": "blender", "script_sha256": _file_sha256(script_src)},
                bound_assets=asset_hashes,
                render_params={"width": 0, "height": 0, "fps": 24, "steps": 0, "frames": int(round(duration_s * 24)), "seed": seed_val},
            )
            out[fd["composite_sha256"]] = fd
    return out


def _load_approved_entry(sid: str, approved_dir: Path) -> tuple[Path, dict] | None:
    try:
        mp4_path = shot_file(approved_dir, sid, ".mp4")
        meta_path = shot_file(approved_dir, sid, ".meta.json")
    except ValueError:
        return None
    if not mp4_path.is_file() or not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict) or meta.get("shot_id") != sid:
        return None
    if meta.get("motion_gate_version") != motion_gate.MOTION_GATE_VERSION:
        return None
    if _file_sha256(mp4_path) != meta.get("clip_sha256"):
        return None
    return mp4_path, meta


def _save_approved_clip(sid: str, clip_file: Path, shot_record: dict, five_dim: dict, approved_dir: Path) -> dict:
    dst_mp4 = shot_file(approved_dir, sid, ".mp4")
    dst_meta = shot_file(approved_dir, sid, ".meta.json")
    approved_dir.mkdir(parents=True, exist_ok=True)
    if clip_file.resolve() != dst_mp4.resolve():
        shutil.copyfile(clip_file, dst_mp4)
    clip_sha = _file_sha256(dst_mp4)
    meta = {
        "shot_id": sid,
        "clip_sha256": clip_sha,
        "composite_sha256": five_dim["composite_sha256"],
        "dimensions": five_dim["dimensions"],
        "motion_gate_version": five_dim["motion_gate_version"],
        "shot_record": shot_record,
    }
    dst_meta.write_bytes(canonical_json_dumps(meta).encode("utf-8"))
    return meta


def compute_comfy_request_fingerprint(
    workflow: str,
    model: str,
    width: int,
    height: int,
    frames: int,
    steps: int,
    seed: int,
    prompt: str,
    ref_files: dict,
    base_dir: Path,
) -> str:
    """Compute deterministic SHA-256 request fingerprint before ComfyUI submission to block duplicate retries (F5.2)."""
    prompt_hash = hashlib.sha256(str(prompt).encode("utf-8")).hexdigest()
    ref_hashes: dict[str, str] = {}
    for key, rel_path in sorted((ref_files or {}).items()):
        p = Path(rel_path)
        if not p.is_absolute():
            p = base_dir / p
        ref_hashes[str(key)] = _file_sha256(p) if p.is_file() else f"missing:{rel_path}"
    payload = {
        "workflow": str(workflow),
        "model": str(model),
        "width": int(width),
        "height": int(height),
        "frames": int(frames),
        "steps": int(steps),
        "seed": int(seed),
        "prompt_hash": prompt_hash,
        "ref_files_hash": sha256_canonical(ref_hashes),
    }
    return sha256_canonical(payload)


_ENV_CONFIG_CODES = frozenset({
    "START_FRAME_NOT_FOUND",
    "HTML_ENTRY_NOT_FOUND",
    "CHAIN_SOURCE_UNAVAILABLE",
    "WORKFLOW_NOT_FOUND",
    "SCHEMA_NOT_FOUND",
    "MISSING_COMFY_NODES",
    "INCOMPATIBLE_COMFY_MODELS",
    "MODEL_MISMATCH_OR_MISSING",
    "NEEDS_GGUF_MODEL",
    "NON_LOOPBACK_URL_BLOCKED",
    "INVALID_COMFY_URL",
    "COMFYUI_CONNECTION_ERROR",
    "COMFYUI_HTTP_SERVER_ERROR",
    "COMFYUI_SUBMIT_FAILED",
    "COMFYUI_UPLOAD_FAILED",
    "INVALID_REQUEST",
    "UNSUPPORTED_ASPECT",
    "DURATION_OUT_OF_RANGE",
})


def classify_shot_failure(
    error_code: str | None,
    error_message: str | None,
    gate_errors: list[dict] | None,
    analysis: dict | None,
    shot: dict,
) -> str:
    """Classify a shot failure into ENV_OR_CONFIG_ERROR, EXECUTION_OOM_OR_TIMEOUT, EXECUTION_BLACK_OR_FROZEN, GATE_DISPUTE, or EXECUTION_OTHER (F5.1)."""
    code_up = str(error_code or "").strip().upper()
    msg_up = str(error_message or "").strip().upper()
    combined = f"{code_up} {msg_up}"

    if code_up in _ENV_CONFIG_CODES or any(
        tok in combined
        for tok in (
            "NON_LOOPBACK", "URLERROR", "HTTPERROR", "CONNECTIONREFUSED",
            "CONNECTION_ERROR", "MISSING_COMFY_NODES", "INCOMPATIBLE_COMFY_MODELS",
        )
    ):
        return "ENV_OR_CONFIG_ERROR"

    if "OOM" in combined or "OUT OF MEMORY" in combined or "TIMEOUT" in combined:
        return "EXECUTION_OOM_OR_TIMEOUT"

    if gate_errors:
        if any(issue.get("code") == "CONTENT_VERIFICATION_UNAVAILABLE" for issue in gate_errors):
            return "ENV_OR_CONFIG_ERROR"
        if any(issue.get("code") in ("VIDEO_FILE_MISSING", "VIDEO_FILE_UNREADABLE") for issue in gate_errors):
            return "EXECUTION_OTHER"
        verdict = str((analysis or {}).get("verdict") or gate_errors[0].get("verdict") or "")
        metrics = (analysis or {}).get("metrics") or gate_errors[0].get("metrics") or {}
        mean_mad = metrics.get("mean_mad")
        mean_luma = metrics.get("mean_luma")

        if (
            verdict in ("REJECT_PURE_BLACK", "REJECT_PARTIAL_FREEZE")
            or (mean_luma is not None and mean_luma < 1.5)
            or (mean_mad is not None and mean_mad < motion_gate.HARD_FREEZE_MEAN_MAD)
        ):
            return "EXECUTION_BLACK_OR_FROZEN"

        cam_raw = str(shot.get("camera_move") or shot.get("camera_motion") or "").strip().lower()
        has_active_camera_decl = bool(cam_raw and cam_raw not in ("static", "locked_off", "none"))
        if shot.get("allow_low_motion") is True or has_active_camera_decl:
            return "GATE_DISPUTE"

    return "EXECUTION_OTHER"


def _save_gate_dispute(
    sid: str,
    clip_file: Path,
    shot: dict,
    gate_errors: list[dict],
    analysis: dict | None,
    review_dir: Path,
) -> dict:
    dispute_dir = safe_rel_path(review_dir, "gate_disputes")
    dst_mp4 = shot_file(dispute_dir, sid, "_dispute.mp4")
    dst_json = shot_file(dispute_dir, sid, "_dispute.json")
    dispute_dir.mkdir(parents=True, exist_ok=True)
    if clip_file.is_file():
        shutil.copyfile(clip_file, dst_mp4)
    payload = {
        "shot_id": sid,
        "failure_category": "GATE_DISPUTE",
        "policy": "quarantined_for_human_calibration_no_auto_retry_no_bypass",
        "video_file": dst_mp4.name if dst_mp4.is_file() else None,
        "declared_camera_move": shot.get("camera_move") or shot.get("camera_motion"),
        "declared_production_intent": shot.get("production_intent"),
        "declared_allow_low_motion": shot.get("allow_low_motion"),
        "declared_low_motion_reason": shot.get("low_motion_reason"),
        "gate_errors": gate_errors,
        "pixel_analysis": analysis,
    }
    dst_json.write_bytes(canonical_json_dumps(payload).encode("utf-8"))
    return {"video": str(dst_mp4), "report": str(dst_json)}


def _quarantine_rejected_clip(sid: str, clip_file: Path, attempt_idx: int, reason: dict, rejected_dir: Path | None) -> Path | None:
    if rejected_dir is None or not clip_file.is_file():
        return None
    ts_ms = int(time.time() * 1000)
    dst_mp4 = shot_file(rejected_dir, sid, f"_attempt{attempt_idx}_{ts_ms}.mp4")
    dst_meta = shot_file(rejected_dir, sid, f"_attempt{attempt_idx}_{ts_ms}.reject.json")
    rejected_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(clip_file, dst_mp4)
    meta = {
        "shot_id": sid,
        "attempt": attempt_idx,
        "quarantined_clip": dst_mp4.name,
        "clip_sha256": _file_sha256(dst_mp4),
        "reason": reason,
    }
    dst_meta.write_bytes(canonical_json_dumps(meta).encode("utf-8"))
    return dst_mp4


def verify_approved_assembly_inputs(
    clip_paths: list[Path],
    shot_ids: list[str],
    approved_dir: Path,
    rejected_dir: Path | None = None,
    expected_composite_hashes: dict[str, str] | None = None,
) -> None:
    """Strictly verify all assembly clips belong to _approved_clips with matching hashes and zero _rejected_clips contamination."""
    if len(clip_paths) != len(shot_ids):
        raise RuntimeError("UNAPPROVED_CLIP_BLOCKED: clip_paths count mismatch")
    resolved_rej = rejected_dir.resolve() if (rejected_dir is not None and rejected_dir.exists()) else None
    for sid, cpath in zip(shot_ids, clip_paths):
        if not cpath.is_file():
            raise RuntimeError(f"UNAPPROVED_CLIP_BLOCKED: missing clip file for {sid}")
        rc = cpath.resolve()
        if resolved_rej is not None and rc.is_relative_to(resolved_rej):
            raise RuntimeError(f"UNAPPROVED_CLIP_BLOCKED: clip for {sid} resides inside _rejected_clips")
        loaded = _load_approved_entry(sid, approved_dir)
        if loaded is None:
            raise RuntimeError(f"UNAPPROVED_CLIP_BLOCKED: shot {sid} lacks valid approved metadata")
        _approved_mp4, meta = loaded
        if _file_sha256(cpath) != meta.get("clip_sha256"):
            raise RuntimeError(f"UNAPPROVED_CLIP_BLOCKED: clip SHA-256 mismatch for {sid}")
        if expected_composite_hashes and sid in expected_composite_hashes:
            if meta.get("composite_sha256") != expected_composite_hashes[sid]:
                raise RuntimeError(f"UNAPPROVED_CLIP_BLOCKED: 5-dim composite hash mismatch for {sid}")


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
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg or not video_path.is_file():
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-protocol_whitelist", "file,pipe", "-sseof", "-0.25", "-i", str(video_path),
        "-update", "1", str(out_png),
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
    comfy_timeout_s: float | None = None,
    project_dir: Path | None = None,
    default_aspect: str = "16:9",
    asset_registry: list | None = None,
    max_generations: int = shot_binding.HARD_GENERATION_CAP,
    allow_demo_templates: bool = True,
    approved_dir: Path | None = None,
    rejected_dir: Path | None = None,
    review_dir: Path | None = None,
    prior_failed_fingerprints: set[str] | None = None,
) -> dict:
    """Render a single shot through hardware-adaptive M3 ComfyUI ladder -> M2 Blender fallback.

    Verifies every produced clip with Motion Gate v2 (pixel + metadata). Never falls back to M1.
    At most `HARD_GENERATION_CAP` (<= 3) engine calls are made for the shot across all engines.
    Director `prompt` and intent fields are strictly immutable across retries (F5).
    """
    original_shot_snapshot = copy.deepcopy(shot)
    sid = str(shot["shot_id"])
    duration_s = float(shot.get("duration_s", 4.0))
    aspect = str(shot.get("aspect_ratio") or default_aspect or "16:9")
    intent = shot_binding.resolve_intent(shot)
    prompt, carried = shot_binding.compose_prompt(shot)
    original_prompt_snapshot = prompt
    profile = probe_report.get("hardware_profile") or {}
    comfy = probe_report.get("comfyui") or {}
    blender = probe_report.get("blender") or {}
    native_media = probe_report.get("native_media") or {}
    attempts: list[dict] = []
    hard_cap = min(3, shot_binding.HARD_GENERATION_CAP)
    budget = _ShotBudget(max(1, min(hard_cap, int(max_generations))))
    failed_fingerprints: set[str] = set(prior_failed_fingerprints or ())
    effective_review_dir = review_dir or (base_dir / "_review")

    def failed(code: str, **extra) -> dict:
        return {"ok": False, "shot_id": sid, "code": code, "attempts": attempts,
                "generations_used": budget.used, "generation_cap": budget.cap, **extra}

    refs = shot_binding.resolve_references(
        shot, asset_registry, base_dir, project_dir, stem=out_rel.stem
    )
    if refs["error"]:
        # An explicitly chosen first frame is a decision. Never swap it for text-to-video.
        return failed(refs["error"], failure_category="ENV_OR_CONFIG_ERROR", user_notice=(
            f"鏡頭 {sid} 指定的起始影格找不到或路徑不允許，已停止生成，不會改用純文字生成頂替。"
        ))
    ref_files = {"start_frame": refs["start_frame"]} if refs["start_frame"] else {}
    context = shot_binding.shot_context(shot, intent, aspect, prompt, refs, base_dir)
    negative = shot_binding.negative_terms(shot)

    def request(seed_override: int | None = None) -> ShotRequest:
        if shot != original_shot_snapshot or prompt != original_prompt_snapshot:
            raise RuntimeError("DIRECTOR_INTENT_MUTATION_FORBIDDEN")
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
            seed=seed_override if seed_override is not None else shot.get("seed"),
            shot_context=context,
        )

    def accept(res, entry: dict, previz_only: bool = False, five_dim: dict | None = None) -> dict | None:
        """Record a finished clip, run Motion Gate, and return the shot outcome if it passes."""
        backend = entry["backend"]
        clip_abs = base_dir / out_rel
        if not res.ok:
            err_msg = res.error_message or res.error_code or f"{backend.upper()}_FAILED"
            fcat = classify_shot_failure(res.error_code, res.error_message, None, None, shot)
            attempts.append({**entry, "status": "render_failed", "error_code": res.error_code, "error": err_msg, "failure_category": fcat})
            # A half-written file would make the next engine fail with OUTPUT_EXISTS.
            if res.error_code != "OUTPUT_EXISTS":
                if clip_abs.is_file():
                    _quarantine_rejected_clip(sid, clip_abs, len(attempts), {"status": "render_failed", "error": err_msg}, rejected_dir)
                clip_abs.unlink(missing_ok=True)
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
            stream, _ = motion_gate._probe_video_stream(clip_abs)
            if stream and stream.get("duration_s"):
                record["actual_duration_s"] = round(stream["duration_s"], 4)
                record["resolution"] = f"{stream['width']}x{stream['height']}"
                if stream["duration_s"] < duration_s - 0.1:
                    record["degraded"] = True
        if shot.get("allow_low_motion") is True and shot.get("production_intent") in ("detail", "performance"):
            record["allow_low_motion"] = True
            record["low_motion_reason"] = shot.get("low_motion_reason") or ""
        if shot.get("camera_move"):
            record["camera_move"] = shot["camera_move"]
        if shot.get("camera_motion"):
            record["camera_motion"] = shot["camera_motion"]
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
            fcat = classify_shot_failure(None, None, gate_errors, analysis, shot)
            att_entry = {**entry, "status": "motion_gate_rejected", "gate_errors": gate_errors, "failure_category": fcat}
            if fcat == "GATE_DISPUTE":
                att_entry["dispute_files"] = _save_gate_dispute(
                    sid, clip_abs, shot, gate_errors, analysis, effective_review_dir
                )
            attempts.append(att_entry)
            _quarantine_rejected_clip(
                sid, clip_abs, len(attempts),
                {"status": "motion_gate_rejected", "failure_category": fcat, "gate_errors": gate_errors, "analysis": analysis},
                rejected_dir,
            )
            clip_abs.unlink(missing_ok=True)
            return None
        attempts.append({**entry, "status": "passed"})
        record["content_analysis"] = analysis
        record["attempts"] = attempts
        record["fallback_used"] = len(attempts) > 1
        record["generations_used"] = budget.used
        if approved_dir is not None and five_dim is not None and clip_abs.is_file():
            meta = _save_approved_clip(sid, clip_abs, record, five_dim, approved_dir)
            record["approval_composite_sha256"] = meta["composite_sha256"]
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
                return failed("HTML_ENTRY_NOT_FOUND", failure_category="ENV_OR_CONFIG_ERROR", user_notice=_html_failure(sid)["user_notice"])
        elif default_html.is_file():
            html_src = default_html
        demo_html = html_src is not None and shot_binding.is_same_text(html_src, default_html)
        if demo_html and not allow_demo_templates:
            attempts.append({"backend": "hyperframes", "status": "skipped_demo_template",
                             "code": "PREVIZ_TEMPLATE_NOT_FILM"})
        elif html_src is not None:
            # One folder per shot, as the CLI expects. The suffix keeps a shot ID that ends in a space
            # or a period usable as a folder name.
            staged_html_rel = Path("_runtime_scripts") / f"{out_rel.stem}_html" / "index.html"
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
            hf_fd = compute_five_dim_hash(
                shot_spec=_canonical_shot_spec(shot, default_aspect),
                workflow_and_model={"backend": "hyperframes", "html_sha256": _file_sha256(html_src)},
                bound_assets=_bound_asset_hashes(refs, base_dir),
                render_params={"width": 0, "height": 0, "fps": 0, "steps": 0, "frames": 0, "seed": shot.get("seed")},
            )
            done = accept(budget.generate(hf_adapter, request()), {"backend": "hyperframes"}, previz_only=demo_html, five_dim=hf_fd)
            if done:
                return done

    demo_blender = workflows_dir / "blender_shot_template.py"
    script_src = blender_script or demo_blender
    blender_ready = bool(allow_blender_fallback and blender.get("installed") and script_src.is_file())
    blender_is_demo = blender_ready and any(
        shot_binding.is_same_script(script_src, t) for t in (demo_blender, BUNDLED_BLENDER_TEMPLATE)
    )
    blender_can_run = blender_ready and (not blender_is_demo or allow_demo_templates)
    reserve = 1 if blender_can_run and budget.cap > 1 else 0

    # 1. Try ComfyUI M3_NEURAL_VIDEO with hardware-adaptive retry ladder & 3-class retry (F5)
    model_mismatch_notices: list[str] = []
    if comfy.get("reachable") and profile.get("neural_video_capable", True):
        try:
            validate_loopback_url(comfy_url)
        except (PermissionError, ValueError) as exc:
            return failed(
                str(exc),
                failure_category="ENV_OR_CONFIG_ERROR",
                user_notice="ComfyUI 連線位址不符本機 loopback 安全規範，環境／配置錯誤 0 次重試立即停機。",
            )
        live_models = comfy.get("live_video_models") or comfy.get("video_models") or []
        wf_candidates = resolve_workflow_candidates(
            workflows_dir, profile, live_models=live_models, has_start_image=bool(ref_files)
        )

        vram_gb = profile.get("vram_gb")
        low_vram_card = isinstance(vram_gb, (int, float)) and vram_gb < 12.0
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
            wf_sc = wf.get("schema") or {}
            matched_model = wf.get("matched_model")
            if not matched_model:
                pats = wf_sc.get("allowed_model_patterns") or []
                notice = (
                    f"工作流 {wf['stem']} 找不到符合 allowed_model_patterns {pats} 的本機模型"
                    f"（偵測到：{live_models or '無'}），禁止跨版本／跨參數量猜測配對。"
                )
                model_mismatch_notices.append(notice)
                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "status": "model_not_matched",
                    "code": "MODEL_MISMATCH_OR_MISSING",
                    "allowed_model_patterns": pats,
                    "live_models": live_models,
                })
                continue

            accepted_formats = wf_sc.get("accepted_formats") or []
            matched_fmt = detect_model_format(matched_model)
            if not is_model_format_accepted(matched_model, accepted_formats):
                notice = f"模型 {matched_model} 格式 ({matched_fmt}) 不在工作流 {wf['stem']} 允許清單 {accepted_formats} 內。"
                model_mismatch_notices.append(notice)
                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "status": "format_not_accepted",
                    "code": "MODEL_MISMATCH_OR_MISSING",
                    "selected_model": matched_model,
                })
                continue

            # Only require quantized weights on <12GB cards when unquantized safetensors is matched
            accepts_quant = any(f in [str(x).lower() for x in accepted_formats] for f in ("gguf", "int8", "fp8")) or not accepted_formats
            if (low_vram_card or bool(profile.get("requires_gguf"))) and accepts_quant and matched_fmt not in ("gguf", "int8", "fp8"):
                gguf_preflight_error = _build_needs_gguf_error(matched_model, str(profile.get("tier") or "8gb"))
                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "status": "preflight_blocked",
                    "code": "NEEDS_GGUF_MODEL",
                    "detail": gguf_preflight_error,
                })
                continue

            wf_timeout_s = float(
                comfy_timeout_s if comfy_timeout_s is not None else (wf_sc.get("default_timeout_s") or 600.0)
            )
            wf_frame_step = int(wf_sc.get("frame_step") or 4)
            wf_size_mult = int(wf_sc.get("size_multiple") or 16)
            ladder = build_retry_ladder(
                profile, aspect_ratio=aspect, frame_step=wf_frame_step, size_multiple=wf_size_mult
            )

            # Check workflow node & strict /object_info model compatibility once before running ladder
            try:
                probe_adapter = ComfyUIAdapter(
                    base_dir=base_dir,
                    server_url=comfy_url,
                    workflow_path=wf["workflow_path"],
                    schema_path=wf["schema_path"],
                    poll_interval_s=comfy_poll_s,
                    timeout_s=wf_timeout_s,
                    override_params={"model_file": matched_model} if matched_model else None,
                )
                deps = probe_adapter.deps_check(require_gguf=(matched_fmt == "gguf"))
            except Exception as exc:
                attempts.append({
                    "backend": "comfyui",
                    "workflow": wf["stem"],
                    "status": "deps_check_error",
                    "failure_category": "ENV_OR_CONFIG_ERROR",
                    "error": str(exc),
                })
                if not blender_can_run:
                    return failed(
                        "COMFYUI_CONNECTION_ERROR",
                        failure_category="ENV_OR_CONFIG_ERROR",
                        user_notice=f"無法連線或查詢 ComfyUI 伺服器 ({exc})，環境／配置錯誤 0 次重試立即停機。",
                    )
                break

            if not deps.get("ok"):
                if deps.get("missing_models") and not deps.get("missing_nodes"):
                    attempts.append({
                        "backend": "comfyui",
                        "workflow": wf["stem"],
                        "status": "skipped_incompatible_models",
                        "code": "MODEL_MISMATCH_OR_MISSING",
                        "failure_category": "ENV_OR_CONFIG_ERROR",
                        "missing_models": deps.get("missing_models", []),
                    })
                    model_mismatch_notices.append(
                        f"工作流 {wf['stem']} 的載入器模型未在伺服器 /object_info 通過同版本驗證：{deps.get('missing_models')}。"
                    )
                else:
                    attempts.append({
                        "backend": "comfyui",
                        "workflow": wf["stem"],
                        "status": "skipped_missing_nodes",
                        "failure_category": "ENV_OR_CONFIG_ERROR",
                        "missing_nodes": deps.get("missing_nodes", []),
                    })
                continue

            base_seed = _comfy_base_seed(shot, prompt)
            step_idx = 0
            seed_offset = 0
            while step_idx < len(ladder) and budget.left(reserve):
                step_cfg = ladder[step_idx]
                attempt_seed = base_seed + seed_offset
                raw_frames = int(round(duration_s * step_cfg["fps"])) + 1
                capped_frames = align_frames_step(
                    raw_frames, frame_step=wf_frame_step, max_frames=step_cfg.get("max_frames")
                )
                w_aligned, h_aligned = align_size_multiple(
                    step_cfg["width"], step_cfg["height"], multiple=wf_size_mult
                )
                fp = compute_comfy_request_fingerprint(
                    workflow=wf["workflow_path"].name,
                    model=str(matched_model or ""),
                    width=w_aligned,
                    height=h_aligned,
                    frames=capped_frames,
                    steps=step_cfg["steps"],
                    seed=attempt_seed,
                    prompt=prompt,
                    ref_files=ref_files,
                    base_dir=base_dir,
                )
                if fp in failed_fingerprints:
                    attempts.append({
                        "backend": "comfyui",
                        "workflow": wf["stem"],
                        "preset": step_cfg["label"],
                        "status": "duplicate_fingerprint_blocked",
                        "code": "DUPLICATE_REQUEST_FINGERPRINT",
                        "fingerprint": fp,
                    })
                    break
                overrides = {
                    "width": w_aligned,
                    "height": h_aligned,
                    "fps": step_cfg["fps"],
                    "steps": step_cfg["steps"],
                    "frames": capped_frames,
                    "negative_prompt_extra": negative,
                }
                if matched_model:
                    overrides["model_file"] = matched_model
                adapter = ComfyUIAdapter(
                    base_dir=base_dir,
                    server_url=comfy_url,
                    workflow_path=wf["workflow_path"],
                    schema_path=wf["schema_path"],
                    poll_interval_s=comfy_poll_s,
                    timeout_s=wf_timeout_s,
                    override_params=overrides,
                )
                res = budget.generate(adapter, request(seed_override=attempt_seed))
                comfy_fd = compute_five_dim_hash(
                    shot_spec=_canonical_shot_spec(shot, default_aspect),
                    workflow_and_model={
                        "backend": "comfyui",
                        "workflow": wf["workflow_path"].name,
                        "workflow_sha256": _file_sha256(wf["workflow_path"]),
                        "schema_sha256": _file_sha256(wf["schema_path"]),
                        "model_name": str(matched_model or ""),
                    },
                    bound_assets=_bound_asset_hashes(refs, base_dir),
                    render_params={
                        "width": w_aligned,
                        "height": h_aligned,
                        "fps": step_cfg["fps"],
                        "steps": step_cfg["steps"],
                        "frames": capped_frames,
                        "seed": attempt_seed,
                    },
                )
                done = accept(
                    res,
                    {"backend": "comfyui", "workflow": wf["stem"], "preset": step_cfg["label"], "seed": attempt_seed, "fingerprint": fp},
                    five_dim=comfy_fd,
                )
                if done:
                    return done
                failed_fingerprints.add(fp)
                last_att = attempts[-1]
                fcat = last_att.get("failure_category") or classify_shot_failure(
                    res.error_code, res.error_message, last_att.get("gate_errors"), None, shot
                )
                if fcat == "ENV_OR_CONFIG_ERROR":
                    return failed(
                        res.error_code or "ENV_OR_CONFIG_ERROR",
                        failure_category="ENV_OR_CONFIG_ERROR",
                        user_notice=f"鏡頭 {sid} 遭遇環境或配置錯誤 ({res.error_code or res.error_message})，0 次重試立即停機。",
                    )
                if fcat == "GATE_DISPUTE":
                    return failed(
                        "MOTION_GATE_DISPUTE",
                        failure_category="GATE_DISPUTE",
                        dispute_files=last_att.get("dispute_files"),
                        user_notice=(
                            f"鏡頭 {sid} 觸發疑似品質關卡爭議，已保留原影片與像素數據至 _review/gate_disputes/，"
                            "不自動重算亦不臨時繞過，交由人工檢視與規則校準。"
                        ),
                    )
                if fcat == "EXECUTION_OOM_OR_TIMEOUT":
                    step_idx += 1
                    continue
                if fcat == "EXECUTION_BLACK_OR_FROZEN":
                    seed_offset += 1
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
        blender_fd = compute_five_dim_hash(
            shot_spec=_canonical_shot_spec(shot, default_aspect),
            workflow_and_model={"backend": "blender", "script_sha256": _file_sha256(script_src)},
            bound_assets=_bound_asset_hashes(refs, base_dir),
            render_params={"width": 0, "height": 0, "fps": 24, "steps": 0, "frames": int(round(duration_s * 24)), "seed": shot.get("seed")},
        )
        done = accept(budget.generate(b_adapter, request()), {"backend": "blender"}, previz_only=blender_is_demo, five_dim=blender_fd)
        if done:
            return done

    # Missing weights are the reason only when no local model could be asked at all.
    model_ran = any(a["backend"] == "comfyui" and a["status"] in ("render_failed", "motion_gate_rejected") for a in attempts)
    for att in attempts:
        if att.get("code") == "NEEDS_GGUF_MODEL" and not model_ran:
            return failed("NEEDS_GGUF_MODEL", failure_category="ENV_OR_CONFIG_ERROR", error_detail=att["detail"], user_notice=att["detail"]["user_notice"])
    if any(att.get("code") == "MODEL_MISMATCH_OR_MISSING" for att in attempts) and not model_ran:
        return failed("MODEL_MISMATCH_OR_MISSING", failure_category="ENV_OR_CONFIG_ERROR", user_notice=" ".join(dict.fromkeys(model_mismatch_notices)))
    if any(att.get("code") == "DUPLICATE_REQUEST_FINGERPRINT" for att in attempts) and not model_ran:
        return failed("DUPLICATE_REQUEST_FINGERPRINT", user_notice=f"鏡頭 {sid} 請求指紋與先前失敗請求相同，已攔截避免無效重送。")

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


def _chain_source(shots: list[dict], index: int, full_shots: list[dict] | None = None) -> str | None:
    """Return the shot id this shot continues from, or None when it does not chain."""
    shot = shots[index]
    ref = shot.get("chain_from")
    if not ref or shot.get("start_frame") or shot.get("reference_image"):
        return None
    if str(ref).lower() == "previous":
        if full_shots is not None:
            sid = str(shot.get("shot_id") or "")
            full_ids = [str(s.get("shot_id") or "") for s in full_shots]
            if sid in full_ids:
                pos = full_ids.index(sid)
                return full_ids[pos - 1] if pos > 0 else "previous"
        return str(shots[index - 1]["shot_id"]) if index else "previous"
    return str(ref)


def _chain_failure(sid: str, source: str) -> dict:
    return {
        "ok": False, "shot_id": sid, "code": "CHAIN_SOURCE_UNAVAILABLE", "chain_from": source,
        "attempts": [],
        "user_notice": f"鏡頭 {sid} 要承接 {source} 的最後一格，但沒有可用的來源畫面，已停止生成該鏡頭。",
    }


def _preflight_shots(
    shots: list[dict],
    asset_registry: list,
    work: Path,
    project_dir: Path,
    full_shots: list[dict] | None = None,
    approved_ids: set[str] | None = None,
) -> list[dict]:
    """Find shots that cannot be rendered as written before any generation is spent."""
    failures = []
    earlier: set[str] = set()
    plan_order = [str(s.get("shot_id") or "") for s in (full_shots if full_shots is not None else shots)]
    for index, shot in enumerate(shots):
        sid = str(shot["shot_id"])
        source = _chain_source(shots, index, full_shots=full_shots)
        if source:
            preceding = set(plan_order[: plan_order.index(sid)]) if sid in plan_order else earlier
            in_approved = bool(approved_ids and source in approved_ids and source in preceding)
            if source not in earlier and not in_approved:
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
            [require_tool("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe",
             "-i", str(work / record["output_path"]), "-map", "0:v:0", "-f", "md5", "-"],
            capture_output=True, text=True, timeout=120.0,
        )
        if r.returncode == 0 and r.stdout.strip():
            by_picture.setdefault(r.stdout.strip(), []).append(record["shot_id"])
    return [sid for ids in by_picture.values() if len(ids) > 1 for sid in ids]


def _extract_frame_at(video_path: Path, timestamp_s: float, out_png: Path) -> bool:
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg or not video_path.is_file():
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-protocol_whitelist", "file,pipe", "-ss", f"{max(0.0, timestamp_s):.4f}", "-i", str(video_path),
        "-frames:v", "1", str(out_png),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=15.0)
        return r.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0
    except (OSError, subprocess.SubprocessError):
        return False


def _collect_shot_reference_paths(shot: dict, rec: dict, asset_registry: list) -> list[str]:
    by_id = {
        str(e["asset_id"]): e
        for e in (asset_registry or [])
        if isinstance(e, dict) and e.get("asset_id")
    }
    paths: list[str] = []
    for key in ("start_frame", "reference_image"):
        val = shot.get(key)
        if isinstance(val, str) and val.strip() and not val.startswith("_runtime_refs/"):
            paths.append(val.strip())
    chained = (rec.get("provenance") or {}).get("chained_from") or shot.get("_chained_from_resolved")
    if chained:
        paths.append(f"chained_from:{chained}")
    for aid in shot.get("asset_refs") or []:
        entry = by_id.get(str(aid))
        if entry and entry.get("path"):
            paths.append(str(entry["path"]))
    return list(dict.fromkeys(paths))


def _generate_review_pack(
    raw_target_shots: list[dict],
    shot_records: list[dict],
    clip_paths: list[Path],
    asset_registry: list,
    work_dir: Path,
    review_dir: Path,
) -> dict:
    """Generate out_dir/_review/continuity_strip.png (head/mid/tail tile) & blank qc_review_template.json (F6.4)."""
    review_dir.mkdir(parents=True, exist_ok=True)
    ref_map: dict[str, list[str]] = {}
    frames_tmp = work_dir / "_runtime_review_frames"
    frames_tmp.mkdir(parents=True, exist_ok=True)

    seq_idx = 0
    all_frames_ok = bool(clip_paths)
    for raw_shot, rec, cpath in zip(raw_target_shots, shot_records, clip_paths):
        sid = str(raw_shot.get("shot_id") or rec.get("shot_id") or "")
        ref_map[sid] = _collect_shot_reference_paths(raw_shot, rec, asset_registry)
        dur = float(rec.get("actual_duration_s") or raw_shot.get("duration_s") or 2.0)
        stream, _ = motion_gate._probe_video_stream(cpath)
        if stream and stream.get("duration_s"):
            dur = float(stream["duration_s"])

        seq_idx += 1
        f_head = frames_tmp / f"frame_{seq_idx:04d}.png"
        ok_h = _extract_frame_at(cpath, 0.0, f_head)

        seq_idx += 1
        f_mid = frames_tmp / f"frame_{seq_idx:04d}.png"
        ok_m = _extract_frame_at(cpath, max(0.0, dur * 0.5), f_mid)

        seq_idx += 1
        f_tail = frames_tmp / f"frame_{seq_idx:04d}.png"
        ok_t = _extract_last_frame(cpath, f_tail)
        all_frames_ok = all_frames_ok and ok_h and ok_m and ok_t

    strip_path = review_dir / "continuity_strip.png"
    strip_ok = False
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg and all_frames_ok and clip_paths:
        n_rows = len(clip_paths)
        vf = (
            f"scale=320:180:force_original_aspect_ratio=decrease,"
            f"pad=320:180:(ow-iw)/2:(oh-ih)/2,"
            f"tile=3x{n_rows}:padding=4:margin=4"
        )
        r = subprocess.run(
            [
                ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-protocol_whitelist", "file,pipe", "-framerate", "1", "-i", str(frames_tmp / "frame_%04d.png"),
                "-vf", vf, "-frames:v", "1", str(strip_path),
            ],
            capture_output=True,
            timeout=30.0,
        )
        strip_ok = r.returncode == 0 and strip_path.is_file() and strip_path.stat().st_size > 0

    strip_rel = "_review/continuity_strip.png" if strip_ok else None
    tpl_payload = qc_score.review_template(
        {"shots": raw_target_shots},
        reference_paths_by_shot=ref_map,
        continuity_strip=strip_rel,
    )
    tpl_path = review_dir / "qc_review_template.json"
    tpl_path.write_bytes(canonical_json_dumps(tpl_payload).encode("utf-8"))
    return {
        "continuity_strip": strip_rel,
        "qc_review_template": "_review/qc_review_template.json",
        "reference_paths": ref_map,
    }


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
    comfy_timeout_s: float | None = None,
) -> dict:
    """Execute real end-to-end video production, verify every shot's pixels, and assemble master MP4."""
    if not all(is_file_stem(s.get("shot_id")) for s in plan["shots"]):
        raise ValueError("INVALID_SHOTLIST: BAD_SHOT_ID")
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
        approved_dir = safe_rel_path(out_dir, "_approved_clips")
        rejected_dir = safe_rel_path(out_dir, "_rejected_clips")
        review_dir = safe_rel_path(out_dir, "_review")

        # Pre-scan existing structurally valid approved clips outside staging_dir
        existing_approved: dict[str, tuple[Path, dict]] = {}
        if approved_dir.is_dir():
            for s_item in shots_all:
                s_id = str(s_item.get("shot_id") or "")
                loaded = _load_approved_entry(s_id, approved_dir)
                if loaded is not None:
                    existing_approved[s_id] = loaded

        # When --retake is used and all non-retake shots already exist in _approved_clips,
        # assemble the complete film sequence while re-rendering only wanted_set.
        if wanted_set and all(str(s["shot_id"]) in wanted_set or str(s["shot_id"]) in existing_approved for s in shots_all):
            target_shots = list(shots_all)

        with staging_dir(out_dir) as work:
            clips_rel: list[str] = []
            shot_records: list[dict] = []
            completed_clips_by_id: dict[str, Path] = {}
            expected_composite_by_id: dict[str, str] = {}
            planned_index = {str(s["shot_id"]): i for i, s in enumerate(shots_all)}
            target_ids = {str(s["shot_id"]) for s in target_shots}

            def matching_approval(shot: dict, stem: str) -> tuple[Path, dict] | None:
                entry = existing_approved.get(str(shot["shot_id"]))
                if entry is None:
                    return None
                refs = shot_binding.resolve_references(shot, asset_registry, work, base_dir, stem=stem)
                if refs["error"]:
                    return None
                candidates = _build_candidate_five_dim_hashes(
                    shot, refs, work, probe_report, wf_dir, blender_script,
                    allow_blender_fallback, project_aspect, allow_demo_templates=False,
                    generation_cap=max_generations,
                )
                composite = entry[1].get("composite_sha256")
                return entry if isinstance(composite, str) and composite in candidates else None

            def bind_chain(shot: dict, prev_sid: str) -> bool:
                sid = str(shot["shot_id"])
                source_index = planned_index.get(prev_sid)
                if source_index is None or source_index >= planned_index[sid]:
                    return False
                prev_clip = completed_clips_by_id.get(prev_sid)
                if prev_clip is None and prev_sid not in target_ids:
                    previous = dict(shots_all[source_index])
                    upstream = _chain_source(shots_all, source_index)
                    if upstream and not bind_chain(previous, upstream):
                        return False
                    approval = matching_approval(previous, f"{source_index + 1:03d}_{prev_sid}")
                    if approval is not None:
                        prev_clip = completed_clips_by_id[prev_sid] = approval[0]
                frame_rel = Path("_runtime_refs") / f"{sid}_chained_from_{prev_sid}.png"
                if prev_clip is None or not _extract_last_frame(prev_clip, safe_rel_path(work, frame_rel.as_posix())):
                    return False
                shot["start_frame"] = frame_rel.as_posix()
                shot["_chained_from_resolved"] = prev_sid
                return True

            failures: list[dict] = _preflight_shots(
                target_shots,
                asset_registry,
                work,
                base_dir,
                full_shots=shots_all,
                approved_ids=set(existing_approved.keys()),
            )

            for idx, raw_shot in enumerate([] if failures else target_shots, 1):
                shot = dict(raw_shot)
                sid = str(shot["shot_id"])
                rel = Path("clips") / f"{idx:03d}_{sid}.mp4"
                force_retake = bool(wanted_set and sid in wanted_set)

                # Resolve optional cross-shot last-frame chaining (chain_from)
                prev_sid = _chain_source(target_shots, idx - 1, full_shots=shots_all)
                if prev_sid and not bind_chain(shot, prev_sid):
                    failures.append(_chain_failure(sid, prev_sid))
                    continue

                # Check 5-dimensional composite SHA-256 cache in _approved_clips (unless explicitly in --retake)
                approval = None if force_retake else matching_approval(shot, rel.stem)
                if approval is not None:
                    cached_mp4, cached_meta = approval
                    cached_comp = cached_meta["composite_sha256"]
                    dst_clip = safe_rel_path(work, rel.as_posix())
                    dst_clip.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(cached_mp4, dst_clip)
                    cached_rec = copy.deepcopy(cached_meta.get("shot_record") or {})
                    cached_rec["shot_id"] = sid
                    cached_rec["output_path"] = rel.as_posix()
                    cached_rec["cache_reused"] = True
                    cached_rec["generations_used"] = 0
                    cached_rec["approval_composite_sha256"] = cached_comp
                    shot_records.append(cached_rec)
                    clips_rel.append(rel.as_posix())
                    completed_clips_by_id[sid] = dst_clip
                    expected_composite_by_id[sid] = cached_comp
                    continue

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
                    approved_dir=approved_dir,
                    rejected_dir=rejected_dir,
                    review_dir=review_dir,
                )
                if not outcome["ok"]:
                    failures.append(outcome)
                    continue
                shot_records.append(outcome["shot"])
                clip_rel_str = str(outcome["shot"]["output_path"])
                clips_rel.append(clip_rel_str)
                completed_clips_by_id[sid] = work / clip_rel_str
                if outcome["shot"].get("approval_composite_sha256"):
                    expected_composite_by_id[sid] = outcome["shot"]["approval_composite_sha256"]

            if failures:
                gguf_fail = next((f for f in failures if f.get("code") == "NEEDS_GGUF_MODEL"), None)
                if gguf_fail:
                    return {
                        "ok": False,
                        "status": "NEEDS_GGUF_MODEL",
                        "delivery_status": "TECH_FAILED",
                        "tech_gate": "FAIL",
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
                    "delivery_status": "TECH_FAILED",
                    "tech_gate": "FAIL",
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
                    "delivery_status": "TECH_FAILED",
                    "tech_gate": "FAIL",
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
                    "delivery_status": "TECH_FAILED",
                    "tech_gate": "FAIL",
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

            # Assemble master film via assemble.py after strict approved-clip hash verification (F1.5)
            clip_paths = [work / c for c in clips_rel]
            verify_approved_assembly_inputs(
                clip_paths=clip_paths,
                shot_ids=[str(r["shot_id"]) for r in shot_records],
                approved_dir=approved_dir,
                rejected_dir=rejected_dir,
                expected_composite_hashes=expected_composite_by_id,
            )
            assembly_clips = audio_pipeline.apply_clip_audio_policy(
                target_shots,
                clip_paths,
                work,
                tts_shot_ids=set(audio_summary.get("tts_shot_ids") or []),
            )
            master_mp4 = work / "film_master.mp4"
            assemble.assemble(assembly_clips, master_mp4, tracks=audio_tracks, original_gain=1.0, reencode=True, overwrite=True)

            total_requested_s = round(sum(float(s.get("duration_s", 4.0)) for s in target_shots), 4)
            total_actual_s = round(sum(float(r.get("actual_duration_s", 0.0)) for r in shot_records), 4)
            duration_shortfall_s = round(max(0.0, total_requested_s - total_actual_s), 3)
            any_degraded = bool(duration_shortfall_s > 0 or any(r.get("degraded") for r in shot_records))
            duration_notice = (
                f"注意：受限於顯存幀數上限，成片總時長為 {total_actual_s:.2f}s，較原要求 {total_requested_s:.2f}s 短少 {duration_shortfall_s:.2f}s。"
                if duration_shortfall_s > 0 else None
            )

            review_pack = _generate_review_pack(
                raw_target_shots=target_shots,
                shot_records=shot_records,
                clip_paths=clip_paths,
                asset_registry=asset_registry,
                work_dir=work,
                review_dir=review_dir,
            )

            # F6.2 & F6.3: 3-tier QC split & strict 4-state delivery_manifest status (never auto-ACCEPTED)
            delivery_payload["status"] = "TECH_PASSED_PENDING_HUMAN"
            delivery_payload["delivery_status"] = "TECH_PASSED_PENDING_HUMAN"
            delivery_payload["tech_gate"] = "PASS"
            delivery_payload["semantic_review"] = "SKIPPED_OFFLINE"
            delivery_payload["semantic_review_policy"] = qc_score.SEMANTIC_REVIEW_POLICY
            delivery_payload["artistic_eval"] = "PENDING"
            delivery_payload["qc_gates"] = {
                "tech_gate": "PASS",
                "semantic_review": "SKIPPED_OFFLINE",
                "semantic_review_policy": qc_score.SEMANTIC_REVIEW_POLICY,
                "artistic_eval": "PENDING",
            }
            delivery_payload["review_artifacts"] = review_pack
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
            # commit_bundle_dir() places every file next to the manifest, so clips are named without "clips/".
            delivery_payload["shots"] = [
                dict(r, output_path=Path(str(r["output_path"])).name) for r in shot_records
            ]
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
                    "delivery_status": "TECH_PASSED_PENDING_HUMAN",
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
            "delivery_status": "TECH_PASSED_PENDING_HUMAN",
            "tech_gate": "PASS",
            "semantic_review": "SKIPPED_OFFLINE",
            "artistic_eval": "PENDING",
            "review_artifacts": review_pack,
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
