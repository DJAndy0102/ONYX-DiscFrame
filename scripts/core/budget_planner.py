#!/usr/bin/env python3
"""Hardware-aware film duration budget planner & chained shot-splitter for ONYX DiscFrame V1.

Solves the 8GB VRAM short-clip dilemma honestly: instead of silently delivering a truncated
short clip when a shot exceeds a GPU tier's max_frames cap, calculates the exact shot count
needed for a target duration (e.g. 30s) and can rebalance long shots into `chain_from`
sub-shots so total runtime is preserved.
"""
import copy
import math

from core.hardware_profiles import build_retry_ladder


def plan_duration_budget(
    target_total_s: float,
    hardware_profile: dict,
    aspect_ratio: str = "16:9",
) -> dict:
    """Compute realistic shot counts and durations per ladder tier for a target film length."""
    target = max(1.0, float(target_total_s))
    vendor = str(hardware_profile.get("vendor") or "cpu_only").lower()
    vram_gb = hardware_profile.get("vram_gb")
    ladder = build_retry_ladder(hardware_profile, aspect_ratio=aspect_ratio)

    tiers: list[dict] = []
    for step in ladder:
        fps = max(1, int(step.get("fps", 16)))
        max_frames = int(step.get("max_frames", 49))
        max_shot_s = round(max_frames / float(fps), 2)
        shot_count = max(1, math.ceil(target / max(0.5, max_shot_s)))
        shot_dur = round(target / shot_count, 2)
        tiers.append({
            "label": step["label"],
            "resolution": f"{step['width']}x{step['height']}",
            "fps": fps,
            "max_frames": max_frames,
            "max_shot_duration_s": max_shot_s,
            "recommended_shot_count": shot_count,
            "recommended_shot_duration_s": shot_dur,
        })

    framepack_eligible = bool(vendor == "nvidia" and isinstance(vram_gb, (int, float)) and vram_gb >= 6.0)
    primary = tiers[0] if tiers else None
    return {
        "target_total_s": target,
        "hardware_tier": hardware_profile.get("tier"),
        "primary_recommendation": primary,
        "tiers": tiers,
        "framepack_eligible": framepack_eligible,
        "framepack_note": (
            "Detected NVIDIA >=6GB GPU: FramePack is an optional long-shot engine (30-60s @ 30fps on RTX 30/40/50) "
            "if you want fewer cuts than Wan 2.2 Q4 short-clip chaining."
            if framepack_eligible else None
        ),
    }


def rebalance_shotlist_for_hardware(plan: dict, hardware_profile: dict, aspect_ratio: str = "16:9") -> dict:
    """Split shots exceeding tier-1 max_shot_duration_s into `chain_from` sub-shots to preserve total runtime."""
    out = copy.deepcopy(plan)
    shots = out.get("shots")
    if not isinstance(shots, list) or not shots:
        return out

    ladder = build_retry_ladder(hardware_profile, aspect_ratio=aspect_ratio)
    if not ladder:
        return out
    t1 = ladder[0]
    max_shot_s = float(t1.get("max_frames", 49)) / float(max(1, int(t1.get("fps", 16))))

    rebalanced: list[dict] = []
    splits_performed = 0
    for shot in shots:
        dur = float(shot.get("duration_s", 4.0))
        if dur <= max_shot_s + 1e-6:
            rebalanced.append(shot)
            continue
        parts = max(2, math.ceil(dur / max_shot_s))
        sub_dur = round(dur / parts, 2)
        base_id = str(shot["shot_id"])
        prev_id = shot.get("chain_from")
        for idx in range(1, parts + 1):
            sub = copy.deepcopy(shot)
            sub_id = f"{base_id}_p{idx}"
            sub["shot_id"] = sub_id
            sub["duration_s"] = sub_dur
            if idx == 1:
                if prev_id:
                    sub["chain_from"] = prev_id
            else:
                sub["chain_from"] = f"{base_id}_p{idx - 1}"
                sub.pop("start_frame", None)
                sub.pop("reference_image", None)
                # Keep dialogue/narration on part 1 only so it isn't spoken twice
                for k in ("dialogue", "narration", "voiceover", "subtitle"):
                    sub.pop(k, None)
            rebalanced.append(sub)
        splits_performed += 1

    out["shots"] = rebalanced
    out["rebalance_summary"] = {
        "hardware_tier": hardware_profile.get("tier"),
        "tier1_max_shot_s": round(max_shot_s, 2),
        "splits_performed": splits_performed,
        "original_shot_count": len(shots),
        "rebalanced_shot_count": len(rebalanced),
    }
    return out
