#!/usr/bin/env python3
"""Motion Fidelity Gate v2: Dual-layer (Metadata + Pixel Content) Anti-Slideshow Verifier.

Blocks static-image slideshows, Ken Burns pan/zoom, and static-image + particle overlays
from masquerading as finished film — even when metadata is spoofed.

Zero third-party Python dependencies (pure stdlib + local ffmpeg/ffprobe).
Fail-Closed policy: in 'film' mode, real pixel-content verification is mandatory unless
--metadata-only is explicitly passed for planning/schema checks; if ffmpeg/ffprobe or the
video file is missing/unreadable, verification FAILS and clearly informs the user why.

Motion classes:
- M3_NEURAL_VIDEO: real neural video generation (I2V/T2V/V2V via ComfyUI, WanGP, Diffusers, cloud video model)
- M2_3D_RENDER: real 3D engine animation (Blender rigged/physics/camera render)
- M1_ANIMATIC_STILLS: geometric animatic, storyboard stills, Ken Burns pan/zoom, particle overlays

CLI: python scripts/core/motion_gate.py --manifest delivery.json [--mode film|preview] [--base-dir DIR] [--metadata-only]
Exit 0 = PASS, Exit 1 = REJECTED / CONTENT_VERIFICATION_FAILED, Exit 2 = malformed input.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core.shot_binding import resolve_intent
from core.tools import find_tool

MOTION_GATE_VERSION = "2.1.0-p0"
MOTION_CLASSES = ("M3_NEURAL_VIDEO", "M2_3D_RENDER", "M1_ANIMATIC_STILLS")
FILM_ALLOWED_CLASSES = frozenset({"M3_NEURAL_VIDEO", "M2_3D_RENDER"})
FORBIDDEN_FILM_BACKENDS = frozenset({
    "animatic",
    "ken_burns",
    "zoompan",
    "still_slideshow",
    "static_image",
    "ffmpeg_still",
    "slideshow",
    "pan_zoom",
    "image_only",
})

# Analysis sampling geometry (fast pure-Python pixel analysis, ~0.2-0.5s per 5s clip)
SAMPLE_W = 96
SAMPLE_H = 54
SAMPLE_FPS = 6
MAX_SAMPLE_FRAMES = 48
LOWPASS_BLOCK = 4  # 96x54 -> 24x13 low-pass grid (filters out high-freq rain/snow particles)
HARD_FREEZE_MEAN_MAD = 0.15

_CONTENT_ANALYSIS_CACHE: dict[tuple[str, str, str], dict] = {}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def _declared_similarity_camera_move(shot: dict) -> str | None:
    """Return declared camera move string if it explicitly declares pan / tilt / zoom / dolly_zoom."""
    ctx = shot.get("shot_context") if isinstance(shot.get("shot_context"), dict) else {}
    for raw in (shot.get("camera_move"), shot.get("camera_motion"), ctx.get("camera_move"), ctx.get("camera_motion")):
        if not isinstance(raw, str) or not raw.strip():
            continue
        norm = raw.strip().lower().replace("-", "_")
        tokens = {t for t in re.split(r"[^a-z0-9]+", norm) if t}
        if "dolly_zoom" in norm or (tokens & {"pan", "tilt", "zoom"}):
            return raw.strip()
    return None


def classify_backend(backend: str | None) -> str:
    """Return conservative motion class inferred from a backend identifier."""
    if not isinstance(backend, str) or not backend.strip():
        return "M1_ANIMATIC_STILLS"
    low = backend.strip().lower()
    if low in FORBIDDEN_FILM_BACKENDS or any(
        tok in low for tok in ("animatic", "ken_burns", "zoompan", "slideshow", "static_still")
    ):
        return "M1_ANIMATIC_STILLS"
    if any(tok in low for tok in ("blender", "unreal", "3d_render", "bpy")):
        return "M2_3D_RENDER"
    if any(tok in low for tok in ("comfyui", "wan", "ltx", "hunyuan", "framepack", "wangp", "veo", "kling", "runway", "seedance", "diffusers", "video")):
        return "M3_NEURAL_VIDEO"
    return "M1_ANIMATIC_STILLS"


def _probe_video_stream(video_path: Path) -> tuple[dict | None, str | None]:
    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        return None, "FFPROBE_MISSING"
    cmd = [
        ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe",
        "-show_streams", "-show_format", "-of", "json", str(video_path),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15.0)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"FFPROBE_EXEC_ERROR:{exc}"
    if r.returncode != 0:
        return None, f"FFPROBE_FAILED:{(r.stderr or '').strip()[:240]}"
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None, "FFPROBE_INVALID_JSON"
    v = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    if not v:
        return None, "NO_VIDEO_STREAM"
    fmt = data.get("format", {})
    dur = None
    for raw in (v.get("duration"), fmt.get("duration")):
        try:
            val = float(raw)
            if math.isfinite(val) and val > 0:
                dur = val
                break
        except (TypeError, ValueError):
            pass
    return {
        "width": v.get("width"),
        "height": v.get("height"),
        "codec_name": v.get("codec_name"),
        "duration_s": dur,
    }, None


def _decode_gray_frames(
    video_path: Path,
    smooth: bool = False,
    duration_s: float | None = None,
) -> tuple[list[bytes], str | None]:
    """Decode grayscale analysis frames uniformly across the FULL clip duration (no 8s blind spot, F4.2)."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        return [], "FFMPEG_MISSING"
    window_s = MAX_SAMPLE_FRAMES / float(SAMPLE_FPS)
    if isinstance(duration_s, (int, float)) and math.isfinite(duration_s) and duration_s > window_s:
        effective_fps = max(0.5, round(MAX_SAMPLE_FRAMES / float(duration_s), 4))
        frame_cap = max(MAX_SAMPLE_FRAMES, int(math.ceil(duration_s * effective_fps)) + 2)
    else:
        effective_fps = float(SAMPLE_FPS)
        frame_cap = MAX_SAMPLE_FRAMES
    vf = (
        f"fps={effective_fps},scale={SAMPLE_W}:{SAMPLE_H}:flags=area,gblur=sigma=0.8,format=gray"
        if smooth else
        f"fps={effective_fps},scale={SAMPLE_W}:{SAMPLE_H}:flags=area,format=gray"
    )
    cmd = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
        "-protocol_whitelist", "file,pipe",
        "-i", str(video_path),
        "-vf", vf,
        "-frames:v", str(frame_cap),
        "-f", "rawvideo", "pipe:1",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=25.0)
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"FFMPEG_EXEC_ERROR:{exc}"
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", errors="replace").strip()[:240]
        return [], f"FFMPEG_DECODE_FAILED:{err}"
    frame_size = SAMPLE_W * SAMPLE_H
    raw = r.stdout
    count = len(raw) // frame_size
    if count < 2:
        return [], f"INSUFFICIENT_FRAMES:{count}"
    frames = [raw[i * frame_size : (i + 1) * frame_size] for i in range(count)]
    return frames, None


def _lowpass_grid(frame: bytes) -> list[float]:
    """4x4 box-average downsample (96x54 -> 24x13) to suppress high-frequency particle noise."""
    gw = SAMPLE_W // LOWPASS_BLOCK
    gh = SAMPLE_H // LOWPASS_BLOCK
    out = [0.0] * (gw * gh)
    inv = 1.0 / (LOWPASS_BLOCK * LOWPASS_BLOCK)
    for by in range(gh):
        y0 = by * LOWPASS_BLOCK
        for bx in range(gw):
            x0 = bx * LOWPASS_BLOCK
            s = 0
            for dy in range(LOWPASS_BLOCK):
                row = (y0 + dy) * SAMPLE_W + x0
                s += sum(frame[row : row + LOWPASS_BLOCK])
            out[by * gw + bx] = s * inv
    return out


def _sample_bilinear(frame: bytes, x: float, y: float) -> float | None:
    ix = int(math.floor(x))
    iy = int(math.floor(y))
    if ix < 0 or iy < 0 or ix >= SAMPLE_W - 1 or iy >= SAMPLE_H - 1:
        return None
    fx = x - ix
    fy = y - iy
    r0 = iy * SAMPLE_W + ix
    r1 = r0 + SAMPLE_W
    return (
        frame[r0] * (1.0 - fx) * (1.0 - fy)
        + frame[r0 + 1] * fx * (1.0 - fy)
        + frame[r1] * (1.0 - fx) * fy
        + frame[r1 + 1] * fx * fy
    )


def _global_similarity_residual(f1: bytes, f2: bytes) -> tuple[float, float, float]:
    """Fit a single global 2D pan+zoom transform (tx, ty, scale) from f1 -> f2 over the central 66% crop.

    For Ken Burns pan/zoom of a static image, a single 2D transform aligns almost the entire frame
    (warped_mad / raw_mad << 0.48). For real video (moving subjects / 3D parallax), no single 2D
    pan+zoom can align foreground and background simultaneously (ratio typically > 0.70).
    """
    xs = list(range(16, SAMPLE_W - 16, 2))
    ys = list(range(9, SAMPLE_H - 9, 2))
    cx, cy = SAMPLE_W * 0.5, SAMPLE_H * 0.5

    def eval_warp(tx: float, ty: float, scale: float) -> float:
        tot = 0.0
        n = 0
        inv_s = 1.0 / scale
        for y in ys:
            sy = cy + (y - cy - ty) * inv_s
            r2 = y * SAMPLE_W
            for x in xs:
                v = _sample_bilinear(f1, cx + (x - cx - tx) * inv_s, sy)
                if v is not None:
                    tot += abs(v - f2[r2 + x])
                    n += 1
        return (tot / n) if n else 999.0

    raw = eval_warp(0.0, 0.0, 1.0)
    if raw < 0.5:
        return raw, raw, 1.0

    best_err, best_p = raw, (0.0, 0.0, 1.0)
    for sc in (0.94, 0.96, 0.98, 1.00, 1.02, 1.04, 1.06, 1.08):
        for ty in (-4.0, -2.0, 0.0, 2.0, 4.0):
            for tx in (-8.0, -4.0, -2.0, 0.0, 2.0, 4.0, 8.0):
                e = eval_warp(tx, ty, sc)
                if e < best_err:
                    best_err, best_p = e, (tx, ty, sc)

    btx, bty, bsc = best_p
    for dsc in (-0.01, -0.005, 0.0, 0.005, 0.01):
        for dty in (-1.0, -0.5, 0.0, 0.5, 1.0):
            for dtx in (-1.0, -0.5, 0.0, 0.5, 1.0):
                e = eval_warp(btx + dtx, bty + dty, bsc + dsc)
                if e < best_err:
                    best_err, best_p = e, (btx + dtx, bty + dty, bsc + dsc)

    return raw, best_err, best_err / max(raw, 1e-6)


def analyze_video_content(video_path: Path, shot_intent: str = "motion") -> dict:
    """Analyze actual decoded video frames to detect static slideshows, partial freezes, Ken Burns, and particle overlays."""
    if not video_path.is_file():
        return {
            "ok": False,
            "verdict": "VIDEO_FILE_MISSING",
            "code": "VIDEO_FILE_MISSING",
            "motion_gate_version": MOTION_GATE_VERSION,
            "user_notice": (
                f"找不到影片檔案 ({video_path.name})，無法進行真實動態像素驗證。"
                "正式電影交付必須提供實際可讀取的影片檔案。"
            ),
            "metrics": {},
        }

    try:
        clip_sha = _file_sha256(video_path)
    except OSError:
        clip_sha = ""
    cache_key = (clip_sha, shot_intent, MOTION_GATE_VERSION)
    if clip_sha and cache_key in _CONTENT_ANALYSIS_CACHE:
        return copy.deepcopy(_CONTENT_ANALYSIS_CACHE[cache_key])

    def _cache_and_return(payload: dict, cacheable: bool = True) -> dict:
        payload["motion_gate_version"] = MOTION_GATE_VERSION
        if clip_sha:
            payload["clip_sha256"] = clip_sha
        if cacheable and clip_sha:
            _CONTENT_ANALYSIS_CACHE[cache_key] = copy.deepcopy(payload)
        return payload

    stream_info, probe_err = _probe_video_stream(video_path)
    if probe_err:
        is_missing_tool = probe_err in ("FFPROBE_MISSING", "FFMPEG_MISSING")
        return _cache_and_return({
            "ok": False,
            "verdict": "CONTENT_VERIFICATION_UNAVAILABLE" if is_missing_tool else "VIDEO_FILE_UNREADABLE",
            "code": "CONTENT_VERIFICATION_UNAVAILABLE" if is_missing_tool else "VIDEO_FILE_UNREADABLE",
            "user_notice": (
                "無法進行真實動態內容驗證：系統缺少 ffprobe/ffmpeg。"
                "請先安裝 FFmpeg 並確認可在終端機執行，才能通過正式電影動態驗收。"
                if is_missing_tool else
                f"影片檔案無法解碼或不含有效視訊軌 ({probe_err})，請確認輸出為完整 MP4 影片後再驗收。"
            ),
            "metrics": {"error": probe_err},
        }, cacheable=not is_missing_tool)

    dur_s = stream_info.get("duration_s")
    frames, dec_err = _decode_gray_frames(video_path, smooth=False, duration_s=dur_s)
    if dec_err:
        is_missing_tool = dec_err in ("FFMPEG_MISSING", "FFPROBE_MISSING")
        return _cache_and_return({
            "ok": False,
            "verdict": "CONTENT_VERIFICATION_UNAVAILABLE" if is_missing_tool else "VIDEO_FILE_UNREADABLE",
            "code": "CONTENT_VERIFICATION_UNAVAILABLE" if is_missing_tool else "VIDEO_FILE_UNREADABLE",
            "user_notice": (
                "無法進行真實動態內容驗證：系統缺少 ffmpeg。正式電影交付必須由 FFmpeg 解碼畫面以防靜態圖片冒充。"
                if is_missing_tool else
                f"影片解碼失敗或影格數不足 ({dec_err})，無法確認真實動態內容。"
            ),
            "metrics": {"error": dec_err, "stream": stream_info},
        }, cacheable=not is_missing_tool)

    n_pairs = len(frames) - 1
    frame_size = SAMPLE_W * SAMPLE_H
    mads: list[float] = []
    lp_grids = [_lowpass_grid(f) for f in frames]
    lp_mads: list[float] = []
    lp_len = len(lp_grids[0])

    for i in range(n_pairs):
        f1, f2 = frames[i], frames[i + 1]
        mad = sum(abs(a - b) for a, b in zip(f1, f2)) / frame_size
        mads.append(mad)
        g1, g2 = lp_grids[i], lp_grids[i + 1]
        lp_mad = sum(abs(a - b) for a, b in zip(g1, g2)) / lp_len
        lp_mads.append(lp_mad)

    mean_luma = sum(sum(f) for f in frames) / (len(frames) * frame_size)
    max_luma = max(max(f) for f in frames)
    mean_mad = sum(mads) / n_pairs
    mean_lp_mad = sum(lp_mads) / n_pairs
    lp_to_raw_ratio = mean_lp_mad / max(mean_mad, 1e-6)
    frozen_pairs = sum(1 for m in mads if m < 0.75)
    frozen_ratio = frozen_pairs / n_pairs
    hard_cut_pairs = sum(1 for m in mads if m > 12.0)
    non_cut_mads = [m for m in mads if m <= 12.0]
    non_cut_mean_mad = (sum(non_cut_mads) / len(non_cut_mads)) if non_cut_mads else mean_mad

    third = max(1, n_pairs // 3)
    seg_slices = {
        "head": mads[:third],
        "mid": mads[third : max(third + 1, 2 * third)],
        "tail": mads[max(third + 1, 2 * third) :] or mads[-third:],
    }
    seg_means = {k: round(sum(v) / max(1, len(v)), 3) for k, v in seg_slices.items()}

    metrics = {
        "sampled_frames": len(frames),
        "duration_s": dur_s,
        "resolution": f"{stream_info.get('width')}x{stream_info.get('height')}",
        "mean_luma": round(mean_luma, 3),
        "max_luma": int(max_luma),
        "mean_mad": round(mean_mad, 3),
        "non_cut_mean_mad": round(non_cut_mean_mad, 3),
        "mean_lowpass_mad": round(mean_lp_mad, 3),
        "lowpass_to_raw_ratio": round(lp_to_raw_ratio, 3),
        "frozen_frame_ratio": round(frozen_ratio, 3),
        "hard_cut_count": hard_cut_pairs,
        "head_mean_mad": seg_means["head"],
        "mid_mean_mad": seg_means["mid"],
        "tail_mean_mad": seg_means["tail"],
    }

    # Rule 0: Pure black broken render
    if mean_luma < 1.5 and max_luma < 8:
        return _cache_and_return({
            "ok": False,
            "verdict": "REJECT_PURE_BLACK",
            "code": "SLIDESHOW_REJECTED",
            "user_notice": (
                f"像素動態驗證退件：畫面為純黑（平均亮度 {mean_luma:.2f}，最大亮度 {max_luma}），"
                "判定為算圖異常純黑輸出，不可作為電影成片交付。"
            ),
            "metrics": metrics,
        })

    # Rule 1: Pure static or slideshow (hard cuts between frozen images)
    if frozen_ratio >= 0.70 or non_cut_mean_mad < 0.70:
        return _cache_and_return({
            "ok": False,
            "verdict": "REJECT_STATIC_SLIDESHOW",
            "code": "SLIDESHOW_REJECTED",
            "user_notice": (
                f"像素動態驗證退件：畫面幾乎完全靜止（靜止影格比例 {frozen_ratio:.0%}，非切鏡平均像素變化 {non_cut_mean_mad:.2f}），"
                "判定為靜態圖片或投影片播放，不可作為電影成片交付。"
            ),
            "metrics": metrics,
        })

    # Rule 1b: Full-clip head/mid/tail partial freeze guard (e.g. 14s video with last 6s frozen, F4.2)
    if isinstance(dur_s, (int, float)) and dur_s >= 5.0 and n_pairs >= 9:
        max_seg_mad = max(seg_means.values())
        for seg_name, seg_vals in seg_slices.items():
            if len(seg_vals) < 3:
                continue
            seg_fr = sum(1 for m in seg_vals if m < 0.50) / len(seg_vals)
            seg_avg = sum(seg_vals) / len(seg_vals)
            if seg_fr >= 0.85 and seg_avg < 0.35 and max_seg_mad >= 1.0:
                return _cache_and_return({
                    "ok": False,
                    "verdict": "REJECT_PARTIAL_FREEZE",
                    "code": "SLIDESHOW_REJECTED",
                    "user_notice": (
                        f"像素動態驗證退件：全片均勻取樣偵測到 {seg_name} 段畫面凍結"
                        f"（該段平均變化 {seg_avg:.2f}，靜止比例 {seg_fr:.0%}），不可作為電影成片交付。"
                    ),
                    "metrics": metrics,
                })

    # Rule 2: Static image + high-frequency particle/rain/noise overlay
    if mean_lp_mad < 0.85 and lp_to_raw_ratio < 0.45:
        return _cache_and_return({
            "ok": False,
            "verdict": "REJECT_PARTICLE_OVER_STATIC",
            "code": "SLIDESHOW_REJECTED",
            "user_notice": (
                f"像素動態驗證退件：僅偵測到高頻顆粒/雨滴類疊加變化（全像素變化 {mean_mad:.2f}，低頻主體結構變化僅 {mean_lp_mad:.2f}），"
                "背景與主體實質靜止，判定為靜態圖疊特效偽裝，不可作為電影成片交付。"
            ),
            "metrics": metrics,
        })

    # Rule 3: Rigid global Ken Burns pan/zoom over a flat static image
    # Use pre-smoothed frames so resampling aliasing doesn't inflate Ken Burns residuals.
    sframes, s_err = _decode_gray_frames(video_path, smooth=True, duration_s=dur_s)
    if not s_err and len(sframes) >= 4 and shot_intent not in ("graphic",):
        stride = 2 if len(sframes) >= 5 else 1
        pair_starts = [0, len(sframes) // 4, len(sframes) // 2, max(0, len(sframes) - stride - 1)]
        seen_idx: set[int] = set()
        raw_vals, warp_vals, ratios = [], [], []
        for idx in pair_starts:
            if idx in seen_idx or idx + stride >= len(sframes):
                continue
            seen_idx.add(idx)
            raw_v, warp_v, rat_v = _global_similarity_residual(sframes[idx], sframes[idx + stride])
            raw_vals.append(raw_v)
            warp_vals.append(warp_v)
            ratios.append(rat_v)
        if ratios:
            mean_warp_raw = sum(raw_vals) / len(raw_vals)
            mean_warped_mad = sum(warp_vals) / len(warp_vals)
            mean_warp_ratio = sum(ratios) / len(ratios)
            metrics["global_warp_raw_mad"] = round(mean_warp_raw, 3)
            metrics["global_warped_mad"] = round(mean_warped_mad, 3)
            metrics["global_warp_residual_ratio"] = round(mean_warp_ratio, 3)
            if mean_warp_raw >= 1.5 and mean_warp_ratio <= 0.48 and mean_warped_mad <= 2.5:
                return _cache_and_return({
                    "ok": False,
                    "verdict": "REJECT_KEN_BURNS_PAN_ZOOM",
                    "code": "SLIDESHOW_REJECTED",
                    "user_notice": (
                        f"像素動態驗證退件：畫面變化幾乎完全可由單一全域 2D 平移/縮放解釋（對齊後殘差僅 {mean_warped_mad:.2f}，殘差比 {mean_warp_ratio:.2f}），"
                        "缺乏真實人物或物體獨立動作，判定為 Ken Burns 圖片平移縮放，不可作為電影成片交付。"
                    ),
                    "metrics": metrics,
                })

    return _cache_and_return({
        "ok": True,
        "verdict": "PASS_REAL_MOTION",
        "code": "PASS",
        "user_notice": None,
        "metrics": metrics,
    })


def _resolve_shot_video_path(shot: dict, base_dir: Path | None) -> Path | None:
    raw = shot.get("output_path") or shot.get("clip_path") or shot.get("video_path")
    if not raw or not isinstance(raw, str):
        return None
    p = Path(raw)
    if not p.is_absolute() and base_dir is not None:
        return (base_dir / p).resolve()
    return p.resolve()


def verify_shot_motion(
    shot: dict,
    delivery_mode: str = "film",
    base_dir: Path | None = None,
    require_content_check: bool = True,
) -> tuple[list[dict], dict | None]:
    """Validate a single shot's motion provenance AND (in film mode) actual decoded video content."""
    if delivery_mode not in ("film", "preview"):
        raise ValueError("delivery_mode must be 'film' or 'preview'")
    issues: list[dict] = []
    sid = str(shot.get("shot_id") or "<unknown>")
    mclass = shot.get("motion_class")
    prov = shot.get("provenance") if isinstance(shot.get("provenance"), dict) else {}
    backend = prov.get("backend") or shot.get("adapter") or ""
    backend_low = str(backend).strip().lower()

    if mclass not in MOTION_CLASSES:
        issues.append({
            "shot_id": sid,
            "code": "MOTION_PROVENANCE_MISSING",
            "message": f"Missing or invalid motion_class ({mclass!r}); expected one of {MOTION_CLASSES}.",
        })
        return issues, None

    if delivery_mode == "preview":
        return issues, None

    # Layer 1: Metadata Provenance Gate
    if mclass not in FILM_ALLOWED_CLASSES:
        issues.append({
            "shot_id": sid,
            "code": "SLIDESHOW_REJECTED",
            "message": (
                f"Shot {sid} has motion_class={mclass}. Static images, pan/zoom (Ken Burns), "
                "or particle overlays cannot be delivered as a finished film. Use M3_NEURAL_VIDEO "
                "(e.g. local ComfyUI Wan 2.2 / LTX-2) or M2_3D_RENDER (Blender)."
            ),
        })
        return issues, None

    if not backend_low or backend_low in FORBIDDEN_FILM_BACKENDS or any(
        tok in backend_low for tok in ("animatic", "ken_burns", "zoompan", "slideshow", "static_still")
    ):
        issues.append({
            "shot_id": sid,
            "code": "SLIDESHOW_REJECTED",
            "message": f"Shot {sid} backend ({backend!r}) is a static/animatic renderer, not true motion.",
        })

    if prov.get("is_static_image_fallback") is True:
        issues.append({
            "shot_id": sid,
            "code": "SLIDESHOW_REJECTED",
            "message": f"Shot {sid} is flagged as static_image_fallback; rejected for film delivery.",
        })

    try:
        shot_intent = resolve_intent(shot)
    except ValueError as exc:
        issues.append({
            "shot_id": sid,
            "code": str(exc),
            "message": f"Shot {sid} has production_intent={shot.get('production_intent')!r}, which the schema does not define.",
            "user_notice": f"鏡頭 {sid} 的 production_intent 不在正式規格內，無法判定驗收標準，已退件。",
        })

    if issues or not require_content_check:
        return issues, None

    # Layer 2: Mandatory Pixel/Content Motion Analysis (Fail-Closed)
    video_path = _resolve_shot_video_path(shot, base_dir)
    if video_path is None:
        issues.append({
            "shot_id": sid,
            "code": "VIDEO_FILE_MISSING",
            "message": (
                f"Shot {sid} lacks output_path/clip_path for real pixel motion verification. "
                "Film delivery cannot pass on metadata alone."
            ),
            "user_notice": f"鏡頭 {sid} 缺少實體影片路徑，無法執行真實動態內容驗證（禁止僅憑 metadata 通過）。",
        })
        return issues, None

    analysis = analyze_video_content(video_path, shot_intent=shot_intent)
    if not analysis["ok"]:
        allow_low = bool(shot.get("allow_low_motion") is True)
        reason = str(shot.get("low_motion_reason") or "").strip()
        declared_intent = shot.get("production_intent")
        mean_mad_val = float((analysis.get("metrics") or {}).get("mean_mad") or 0.0)
        # F4.3: Allow declared detail OR performance low-motion with reason, while keeping hard freeze block (<0.15) on performance
        if (
            analysis["verdict"] == "REJECT_STATIC_SLIDESHOW"
            and declared_intent in ("detail", "performance")
            and allow_low
            and reason
            and not (declared_intent == "performance" and mean_mad_val < HARD_FREEZE_MEAN_MAD)
        ):
            analysis = dict(analysis)
            analysis["ok"] = True
            analysis["verdict"] = "WARN_LOW_MOTION"
            analysis["code"] = "WARN_LOW_MOTION"
            analysis["warning"] = (
                f"鏡頭 {sid} 屬於宣告低動態鏡頭（{declared_intent}，理由：{reason}，mean_mad={mean_mad_val:.3f}），"
                "單鏡以 WARN_LOW_MOTION 放行，但全片仍須符合至少 70% 真實動態鏡頭門檻。"
            )
            return issues, analysis

        # F4.4: Real M2/M3 shot with explicitly declared pan/tilt/zoom/dolly_zoom downgrades 2D similarity warp to warning
        declared_cam = _declared_similarity_camera_move(shot)
        if analysis["verdict"] == "REJECT_KEN_BURNS_PAN_ZOOM" and declared_cam:
            m = analysis.get("metrics") or {}
            analysis = dict(analysis)
            analysis["ok"] = True
            analysis["verdict"] = "WARN_DECLARED_CAMERA_WARP"
            analysis["code"] = "WARN_DECLARED_CAMERA_WARP"
            analysis["warning"] = (
                f"鏡頭 {sid} 明確宣告運鏡 ({declared_cam}) 觸發全域 2D 相似變換相似性警告"
                f"（raw_mad={m.get('global_warp_raw_mad')}, warped_mad={m.get('global_warped_mad')}, "
                f"residual_ratio={m.get('global_warp_residual_ratio')}），因屬真實 {mclass} 引擎且已宣告運鏡，降級為 warning 放行。"
            )
            return issues, analysis

        issues.append({
            "shot_id": sid,
            "code": analysis["code"],
            "verdict": analysis["verdict"],
            "message": analysis["user_notice"] or f"Shot {sid} failed pixel motion verification ({analysis['verdict']}).",
            "user_notice": analysis["user_notice"],
            "metrics": analysis["metrics"],
        })
    return issues, analysis


def verify_delivery(
    manifest: dict,
    delivery_mode: str = "film",
    base_dir: Path | None = None,
    require_content_check: bool = True,
) -> dict:
    """Verify all shots in a delivery manifest. Fails closed on missing/unverifiable media."""
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    shots = manifest.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("manifest must contain a non-empty 'shots' list")

    errors: list[dict] = []
    content_reports: dict[str, dict] = {}
    counts = {k: 0 for k in MOTION_CLASSES}
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot entry must be an object")
        mc = shot.get("motion_class")
        if mc in counts:
            counts[mc] += 1
        sid = str(shot.get("shot_id") or "<unknown>")
        shot_errors, analysis = verify_shot_motion(
            shot,
            delivery_mode=delivery_mode,
            base_dir=base_dir,
            require_content_check=require_content_check,
        )
        if delivery_mode == "film" and (shot.get("provenance") or {}).get("previz_only") is True:
            shot_errors = [*shot_errors, {
                "shot_id": sid,
                "code": "PREVIZ_TEMPLATE_NOT_FILM",
                "message": f"Shot {sid} was rendered by a bundled demo template that does not stage this shot.",
                "user_notice": f"鏡頭 {sid} 是內建示範畫面，與劇本無關，不能當成片交付。",
            }]
        errors.extend(shot_errors)
        if analysis is not None:
            content_reports[sid] = analysis

    warnings: list[str] = []
    if delivery_mode == "film" and require_content_check and content_reports:
        for sid, rep in content_reports.items():
            if rep.get("verdict") == "WARN_DECLARED_CAMERA_WARP" and rep.get("warning"):
                warnings.append(rep["warning"])
        warn_low = [sid for sid, rep in content_reports.items() if rep.get("verdict") == "WARN_LOW_MOTION"]
        if warn_low:
            real_pass = sum(
                1 for rep in content_reports.values()
                if rep.get("verdict") in ("PASS_REAL_MOTION", "WARN_DECLARED_CAMERA_WARP")
            )
            real_ratio = real_pass / max(1, len(shots))
            for sid in warn_low:
                w = content_reports[sid].get("warning")
                if w:
                    warnings.append(w)
            if real_ratio < 0.70:
                errors.append({
                    "shot_id": ",".join(warn_low),
                    "code": "SLIDESHOW_REJECTED",
                    "verdict": "REJECT_EXCESSIVE_LOW_MOTION_RATIO",
                    "message": (
                        f"Only {real_pass}/{len(shots)} ({real_ratio:.0%}) shots passed real motion; "
                        "at least 70% real motion is required when allow_low_motion is used."
                    ),
                    "user_notice": (
                        f"全片真實動態鏡頭比例僅 {real_pass}/{len(shots)}（{real_ratio:.0%}），低於 70% 門檻；"
                        "禁止藉由標記 allow_low_motion 讓投影片通過成片驗收。"
                    ),
                })

    passed = len(errors) == 0
    if passed:
        status = "PASS"
    elif any(e["code"] == "SLIDESHOW_REJECTED" for e in errors):
        status = "SLIDESHOW_REJECTED"
    elif any(e["code"] == "PREVIZ_TEMPLATE_NOT_FILM" for e in errors):
        status = "PREVIZ_TEMPLATE_NOT_FILM"
    elif any(e["code"] in ("CONTENT_VERIFICATION_UNAVAILABLE", "VIDEO_FILE_UNREADABLE", "VIDEO_FILE_MISSING") for e in errors):
        status = "CONTENT_VERIFICATION_FAILED"
    else:
        status = "MOTION_PROVENANCE_MISSING"

    user_notices = [e["user_notice"] for e in errors if e.get("user_notice")]
    return {
        "passed": passed,
        "motion_gate_version": MOTION_GATE_VERSION,
        "delivery_mode": delivery_mode,
        "content_verification_enabled": bool(require_content_check and delivery_mode == "film"),
        "status": status,
        "shot_count": len(shots),
        "motion_class_counts": counts,
        "content_analysis": content_reports,
        "errors": errors,
        "warnings": warnings,
        "user_notices": user_notices,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="Path to delivery/shot provenance JSON.")
    parser.add_argument("--mode", choices=("film", "preview"), default="film")
    parser.add_argument("--base-dir", default=None, help="Base directory for resolving relative shot output paths.")
    parser.add_argument(
        "--metadata-only",
        action="store_true",
        help="Skip pixel content decoding (planning/schema check only; NOT for final film delivery).",
    )
    args = parser.parse_args()
    try:
        manifest_path = Path(args.manifest).resolve()
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        base = Path(args.base_dir).resolve() if args.base_dir else manifest_path.parent
        report = verify_delivery(
            data,
            delivery_mode=args.mode,
            base_dir=base,
            require_content_check=not args.metadata_only,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": "INVALID_INPUT", "detail": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
