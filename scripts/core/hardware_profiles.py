#!/usr/bin/env python3
"""Hardware-adaptive inference profiles and runtime fallback ladders (pure Python stdlib).

Translates probed GPU vendor (AMD ROCm / NVIDIA CUDA / CPU-only), VRAM, RAM, and
live ComfyUI server capabilities into concrete resolution/FPS/step presets,
launch flags, workflow selections, and OOM step-down retry ladders.
"""
import json
from pathlib import Path
import re

SKILL_ROOT = Path(__file__).resolve().parents[2]
BUNDLED_WORKFLOWS_DIR = SKILL_ROOT / "assets" / "workflows"

DEFAULT_ASPECT_SIZES = {
    "16:9": {"high": (1280, 704), "mid": (832, 480), "low": (640, 384)},
    "9:16": {"high": (704, 1280), "mid": (480, 832), "low": (384, 640)},
    "1:1": {"high": (768, 768), "mid": (512, 512), "low": (384, 384)},
    "2.39:1": {"high": (1280, 544), "mid": (832, 352), "low": (640, 272)},
}


def detect_model_format(filename: str) -> str:
    """Detect weight quantization / container format from model filename."""
    low = Path(str(filename or "")).name.lower()
    if low.endswith(".gguf"):
        return "gguf"
    if re.search(r"(?<![a-z0-9])(int8|int4)(?![a-z0-9])", low):
        return "int8"
    if re.search(r"(?<![a-z0-9])(fp8|e4m3|e4m3fn|e5m2)(?![a-z0-9])", low):
        return "fp8"
    if low.endswith((".safetensors", ".ckpt", ".pt", ".pth", ".bin")):
        return "safetensors"
    return "unknown"


def is_model_format_accepted(filename: str, accepted_formats: list[str] | None) -> bool:
    if not accepted_formats:
        return True
    allowed = {str(f).strip().lower() for f in accepted_formats if str(f).strip()}
    if not allowed:
        return True
    fmt = detect_model_format(filename)
    if fmt in allowed:
        return True
    # Quantized fp8/int8 weights stored in .safetensors containers also satisfy "safetensors"
    if fmt in ("fp8", "int8") and str(filename).lower().endswith(".safetensors") and "safetensors" in allowed:
        return True
    return False


def _load_workflow_schema(stem: str, workflows_dir: Path | None = None) -> dict:
    wf_dir = workflows_dir or BUNDLED_WORKFLOWS_DIR
    sc_path = wf_dir / f"{stem}.schema.json"
    if sc_path.is_file():
        try:
            data = json.loads(sc_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {}


def _compile_strict_model_pattern(pattern: str) -> re.Pattern:
    """Compile a glob pattern with strict token boundaries for version numbers and parameter sizes (e.g. 5b vs 14b, 2.3 vs 2.5)."""
    low = pattern.strip().lower()
    parts: list[str] = []
    i = 0
    while i < len(low):
        ch = low[i]
        if ch == "*":
            parts.append(".*")
            i += 1
        elif ch == "?":
            parts.append(".")
            i += 1
        else:
            m_scale = re.match(r"(\d+(?:\.\d+)?b)(?![a-z0-9])", low[i:])
            m_ver = re.match(r"(\d+[._]\d+)(?![0-9])", low[i:])
            if m_scale:
                tok = m_scale.group(1)
                parts.append(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])")
                i += len(tok)
            elif m_ver:
                tok = m_ver.group(1)
                parts.append(rf"(?<![0-9]){re.escape(tok)}(?![0-9])")
                i += len(tok)
            else:
                parts.append(re.escape(ch))
                i += 1
    return re.compile("^" + "".join(parts) + "$")


def _extract_param_scales(name: str) -> set[str]:
    return set(re.findall(r"(?<![a-z0-9])(\d+(?:\.\d+)?b)(?![a-z0-9])", name.lower()))


def _matches_workflow_patterns(model_name: str, patterns: list[str]) -> bool:
    base = Path(str(model_name)).name.lower()
    model_scales = _extract_param_scales(base)
    for pat in patterns:
        if not isinstance(pat, str) or not pat.strip():
            continue
        pat_scales = _extract_param_scales(pat)
        # If the pattern specifies a parameter scale (e.g. 5b), forbid filenames declaring a conflicting scale (e.g. 14b)
        if pat_scales and model_scales and model_scales != pat_scales:
            continue
        if _compile_strict_model_pattern(pat).match(base):
            return True
    return False


def _size_for_aspect(aspect_ratio: str, quality_tier: str) -> tuple[int, int]:
    table = DEFAULT_ASPECT_SIZES.get(aspect_ratio, DEFAULT_ASPECT_SIZES["16:9"])
    return table.get(quality_tier, table["mid"])


def select_hardware_profile(
    gpus: list[dict],
    max_vram_mib: int | None,
    physical_ram_mib: int | None,
    comfy: dict | None = None,
    blender: dict | None = None,
    system: str = "",
) -> dict:
    """Return a concrete, hardware-adapted execution profile and fallback order."""
    vendors = {str(g.get("vendor") or "").lower() for g in (gpus or [])}
    has_nvidia = "nvidia" in vendors
    has_amd = "amd" in vendors
    vram_gb = (max_vram_mib / 1024.0) if isinstance(max_vram_mib, (int, float)) and max_vram_mib > 0 else None
    ram_gb = (physical_ram_mib / 1024.0) if isinstance(physical_ram_mib, (int, float)) and physical_ram_mib > 0 else None
    is_win = str(system).lower().startswith("win")
    comfy_reachable = bool((comfy or {}).get("reachable"))
    blender_installed = bool((blender or {}).get("installed"))

    comfy_flags: list[str] = []
    if has_amd:
        if vram_gb is not None and vram_gb >= 14.0:
            comfy_flags = ["--reserve-vram", "3", "--disable-pinned-memory", "--fp16-vae"]
        elif vram_gb is not None and vram_gb >= 7.0:
            comfy_flags = ["--lowvram", "--reserve-vram", "2", "--disable-pinned-memory", "--fp16-vae"]
        else:
            comfy_flags = ["--lowvram", "--disable-pinned-memory", "--fp16-vae"]
    elif has_nvidia and vram_gb is not None and vram_gb <= 10.0:
        comfy_flags = ["--lowvram"]

    # Determine hardware tier
    if has_amd and (vram_gb is None or vram_gb >= 14.0):
        tier = "amd_rocm_16gb_plus"
        neural_ok = True
        quality_ladder = [
            {"label": "480p_cinema_24fps", "quality_tier": "mid", "fps": 24, "steps": 16, "max_frames": 81},
            {"label": "480p_oom_fallback", "quality_tier": "mid", "fps": 16, "steps": 16, "max_frames": 49},
            {"label": "384p_emergency_fallback", "quality_tier": "low", "fps": 16, "steps": 12, "max_frames": 49},
        ]
        preferred_workflows = ["wan22_ti2v_5b", "ltx23_i2v"]
        quant_hint = "fp8_or_q8_gguf"
    elif has_amd and vram_gb >= 7.0:
        tier = "amd_rocm_8gb"
        neural_ok = True
        quality_ladder = [
            {"label": "480p_standard", "quality_tier": "mid", "fps": 16, "steps": 16, "max_frames": 49},
            {"label": "384p_oom_fallback", "quality_tier": "low", "fps": 16, "steps": 12, "max_frames": 33},
        ]
        preferred_workflows = ["wan22_ti2v_5b"]
        quant_hint = "q4_k_m_gguf"
    elif has_nvidia and (vram_gb is not None and vram_gb >= 14.0):
        tier = "nvidia_cuda_16gb_plus"
        neural_ok = True
        quality_ladder = [
            {"label": "720p_standard", "quality_tier": "high", "fps": 24, "steps": 20, "max_frames": 121},
            {"label": "480p_oom_fallback", "quality_tier": "mid", "fps": 16, "steps": 16, "max_frames": 81},
            {"label": "384p_emergency_fallback", "quality_tier": "low", "fps": 16, "steps": 12, "max_frames": 49},
        ]
        preferred_workflows = ["wan22_ti2v_5b", "ltx23_i2v"]
        quant_hint = "fp8_or_fp16"
    elif has_nvidia and (vram_gb is None or vram_gb >= 7.0):
        tier = "nvidia_cuda_8gb"
        neural_ok = True
        quality_ladder = [
            {"label": "480p_low_vram", "quality_tier": "mid", "fps": 16, "steps": 16, "max_frames": 49},
            {"label": "384p_oom_fallback", "quality_tier": "low", "fps": 16, "steps": 12, "max_frames": 33},
        ]
        preferred_workflows = ["wan22_ti2v_5b"]
        quant_hint = "q4_k_m_gguf"
    else:
        tier = "low_vram_or_cpu_only"
        neural_ok = False
        quality_ladder = []
        preferred_workflows = []
        quant_hint = "none_use_blender_or_cloud"

    # Build ordered backend fallback chain (NEVER includes M1 static slideshow)
    backend_order: list[str] = []
    if neural_ok and comfy_reachable:
        backend_order.append("comfyui_http_loopback")
    elif comfy_reachable and not gpus:
        # Mock / remote-driver loopback ComfyUI without local nvidia-smi/rocm-smi
        neural_ok = True
        quality_ladder = [
            {"label": "480p_safe_default", "quality_tier": "mid", "fps": 24, "steps": 16, "max_frames": 81},
            {"label": "384p_oom_fallback", "quality_tier": "low", "fps": 16, "steps": 12, "max_frames": 49},
        ]
        preferred_workflows = ["wan22_ti2v_5b", "ltx23_i2v"]
        backend_order.append("comfyui_http_loopback")
    if blender_installed:
        backend_order.append("blender_headless_cli")

    offload_mode = (
        "ram_offload_recommended"
        if (neural_ok and vram_gb is not None and vram_gb <= 12.0 and ram_gb is not None and ram_gb >= 24.0)
        else "standard"
    )

    requires_gguf = _determine_requires_gguf(
        neural_ok=neural_ok,
        has_gpu=bool(has_nvidia or has_amd),
        vram_gb=vram_gb,
        preferred_workflows=preferred_workflows,
        comfy=comfy,
    )

    return {
        "tier": tier,
        "vendor": "amd" if has_amd else ("nvidia" if has_nvidia else "cpu_only"),
        "vram_gb": round(vram_gb, 2) if vram_gb is not None else None,
        "ram_gb": round(ram_gb, 2) if ram_gb is not None else None,
        "neural_video_capable": neural_ok,
        "requires_gguf": requires_gguf,
        "quantization_hint": quant_hint,
        "offload_mode": offload_mode,
        "comfy_launch_flags": comfy_flags,
        "preferred_workflows": preferred_workflows,
        "quality_ladder": quality_ladder,
        "backend_fallback_order": backend_order,
        "windows_rocm_note": (
            "Use AMD Software: PyTorch on Windows Edition 7.2+ (ROCm 7.2) or WSL2 ROCm with --lowvram --disable-pinned-memory."
            if (has_amd and is_win) else None
        ),
    }


def _determine_requires_gguf(
    neural_ok: bool,
    has_gpu: bool,
    vram_gb: float | None,
    preferred_workflows: list[str],
    comfy: dict | None,
    workflows_dir: Path | None = None,
) -> bool:
    """Determine if GGUF quantization is required based on workflow accepted_formats and live available formats (F2.5)."""
    if not neural_ok or not has_gpu or vram_gb is None or vram_gb >= 12.0:
        return False
    schemas = [_load_workflow_schema(s, workflows_dir) for s in (preferred_workflows or [])]
    schemas = [sc for sc in schemas if sc]
    if schemas:
        # If no preferred workflow accepts gguf at all, never force gguf
        if not any("gguf" in [str(x).lower() for x in (sc.get("accepted_formats") or [])] for sc in schemas):
            return False
    live_models = list((comfy or {}).get("live_video_models") or (comfy or {}).get("video_models") or [])
    for m in live_models:
        fmt = detect_model_format(str(m))
        if fmt in ("int8", "fp8"):
            # Low-VRAM quantized non-GGUF formats are available and accepted
            if not schemas or any(is_model_format_accepted(str(m), sc.get("accepted_formats")) for sc in schemas):
                return False
    return True


def align_frames_step(target_frames: int, frame_step: int = 4, max_frames: int | None = None) -> int:
    """Align frame count down to k*frame_step + 1 (e.g. 4n+1 for Wan, 8n+1 for LTX), capped by max_frames."""
    step = max(1, int(frame_step))
    min_frames = step + 1
    capped = int(target_frames)
    if max_frames is not None:
        capped = min(capped, int(max_frames))
    if capped < min_frames:
        return min_frames
    return ((capped - 1) // step) * step + 1


def align_frames_4n1(target_frames: int, max_frames: int | None = None) -> int:
    """Align frame count down to 4n+1 (minimum 5), capped by max_frames if given."""
    return align_frames_step(target_frames, frame_step=4, max_frames=max_frames)


def align_size_multiple(width: int, height: int, multiple: int = 16) -> tuple[int, int]:
    """Align width and height down to a positive multiple (e.g. 32 for LTX-2.3, 16 for Wan 2.2)."""
    m = max(2, int(multiple))
    return max(m, (int(width) // m) * m), max(m, (int(height) // m) * m)


def build_retry_ladder(profile: dict, aspect_ratio: str = "16:9", frame_step: int = 4, size_multiple: int = 16) -> list[dict]:
    """Expand a hardware profile's quality_ladder into concrete (width, height, fps, steps, max_frames) dicts."""
    steps_out: list[dict] = []
    for entry in profile.get("quality_ladder") or []:
        w, h = _size_for_aspect(aspect_ratio, entry.get("quality_tier", "mid"))
        w, h = align_size_multiple(w, h, multiple=size_multiple)
        mf = align_frames_step(int(entry.get("max_frames", 49)), frame_step=frame_step)
        steps_out.append({
            "label": entry.get("label", "default"),
            "width": w,
            "height": h,
            "fps": int(entry.get("fps", 16)),
            "steps": int(entry.get("steps", 16)),
            "max_frames": mf,
        })
    if not steps_out:
        w, h = _size_for_aspect(aspect_ratio, "mid")
        w, h = align_size_multiple(w, h, multiple=size_multiple)
        steps_out.append({
            "label": "safe_default",
            "width": w,
            "height": h,
            "fps": 16,
            "steps": 16,
            "max_frames": align_frames_step(49, frame_step=frame_step),
        })
    return steps_out


def match_live_model_for_workflow(
    stem: str,
    live_models: list[str],
    schema: dict | None = None,
    workflows_dir: Path | None = None,
) -> str | None:
    """Strictly match a live ComfyUI model filename against the workflow schema's allowed_model_patterns (F2.2)."""
    if not live_models:
        return None
    sc = schema if isinstance(schema, dict) else _load_workflow_schema(stem, workflows_dir)
    patterns = sc.get("allowed_model_patterns")
    accepted_formats = sc.get("accepted_formats")
    if isinstance(patterns, list) and patterns:
        for m in live_models:
            if _matches_workflow_patterns(str(m), patterns) and is_model_format_accepted(str(m), accepted_formats):
                return m
        return None

    # Fallback only for custom unbundled schemas without allowed_model_patterns: require exact stem match
    low_stem = stem.lower()
    for m in live_models:
        if low_stem in Path(str(m)).name.lower() and is_model_format_accepted(str(m), accepted_formats):
            return m
    return None


def resolve_workflow_candidates(
    workflows_dir: Path,
    profile: dict,
    live_models: list[str] | None = None,
    has_start_image: bool = False,
) -> list[dict]:
    """Return ordered workflow/schema file pairs with strict live-detected model matches."""
    base_pref = list(profile.get("preferred_workflows") or ["wan22_ti2v_5b", "ltx23_i2v"])
    preferred: list[str] = []
    if not has_start_image:
        preferred.append("wan22_t2v_5b")
    for stem in base_pref:
        if stem not in preferred:
            preferred.append(stem)
    # Include any other bundled workflows as secondary candidates
    if workflows_dir.is_dir():
        for wf in sorted(workflows_dir.glob("*.workflow.json")):
            stem = wf.name[: -len(".workflow.json")]
            if stem not in preferred:
                preferred.append(stem)

    candidates: list[dict] = []
    for stem in preferred:
        wf_path = workflows_dir / f"{stem}.workflow.json"
        sc_path = workflows_dir / f"{stem}.schema.json"
        if wf_path.is_file() and sc_path.is_file():
            sc_data = _load_workflow_schema(stem, workflows_dir)
            candidates.append({
                "stem": stem,
                "workflow_path": wf_path,
                "schema_path": sc_path,
                "schema": sc_data,
                "matched_model": match_live_model_for_workflow(
                    stem, live_models or [], schema=sc_data, workflows_dir=workflows_dir
                ),
            })
    return candidates
