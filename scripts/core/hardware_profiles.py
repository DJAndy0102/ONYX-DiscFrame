#!/usr/bin/env python3
"""Hardware-adaptive inference profiles and runtime fallback ladders (pure Python stdlib).

Translates probed GPU vendor (AMD ROCm / NVIDIA CUDA / CPU-only), VRAM, RAM, and
live ComfyUI server capabilities into concrete resolution/FPS/step presets,
launch flags, workflow selections, and OOM step-down retry ladders.
"""
from pathlib import Path

DEFAULT_ASPECT_SIZES = {
    "16:9": {"high": (1280, 704), "mid": (832, 480), "low": (640, 384)},
    "9:16": {"high": (704, 1280), "mid": (480, 832), "low": (384, 640)},
    "1:1": {"high": (768, 768), "mid": (512, 512), "low": (384, 384)},
    "2.39:1": {"high": (1280, 544), "mid": (832, 352), "low": (640, 272)},
}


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

    requires_gguf = bool(neural_ok and (has_nvidia or has_amd) and vram_gb is not None and vram_gb < 14.0)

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


def align_frames_4n1(target_frames: int, max_frames: int | None = None) -> int:
    """Align frame count down to 4n+1 (minimum 5), capped by max_frames if given."""
    capped = int(target_frames)
    if max_frames is not None:
        capped = min(capped, int(max_frames))
    if capped < 5:
        return 5
    return ((capped - 1) // 4) * 4 + 1


def build_retry_ladder(profile: dict, aspect_ratio: str = "16:9") -> list[dict]:
    """Expand a hardware profile's quality_ladder into concrete (width, height, fps, steps, max_frames) dicts."""
    steps_out: list[dict] = []
    for entry in profile.get("quality_ladder") or []:
        w, h = _size_for_aspect(aspect_ratio, entry.get("quality_tier", "mid"))
        mf = align_frames_4n1(int(entry.get("max_frames", 49)))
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
        steps_out.append({"label": "safe_default", "width": w, "height": h, "fps": 16, "steps": 16, "max_frames": 49})
    return steps_out


def match_live_model_for_workflow(stem: str, live_models: list[str]) -> str | None:
    """Pick the best matching live-detected ComfyUI model filename for a workflow stem."""
    if not live_models:
        return None
    low_stem = stem.lower()
    if "wan" in low_stem:
        keywords = ("wan2.2", "wan2_2", "wan22", "wan2.1", "wan21", "wan")
    elif "ltx" in low_stem:
        keywords = ("ltx-2.3", "ltx2.3", "ltx-2", "ltx2", "ltxv", "ltx")
    else:
        keywords = (low_stem,)
    for kw in keywords:
        for m in live_models:
            if kw in m.lower():
                return m
    return None


def resolve_workflow_candidates(
    workflows_dir: Path,
    profile: dict,
    live_models: list[str] | None = None,
    has_start_image: bool = False,
) -> list[dict]:
    """Return ordered workflow/schema file pairs with optional live-detected model overrides.

    When has_start_image is False, pure text-to-video workflows (e.g. wan22_t2v_5b) are
    prioritized ahead of I2V workflows that require a start frame.
    """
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
            candidates.append({
                "stem": stem,
                "workflow_path": wf_path,
                "schema_path": sc_path,
                "matched_model": match_live_model_for_workflow(stem, live_models or []),
            })
    return candidates
