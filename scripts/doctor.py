#!/usr/bin/env python3
"""Pre-flight environment doctor for ONYX DiscFrame V1 (pure stdlib, loopback-only).

Runs one-command real-machine diagnostics before filming:
- FFmpeg / ffprobe execution smoke test (catches Windows sandbox 0x000000000000005C)
- Verified hardware encoders vs listed encoders
- GPU tier, requires_gguf, recommended comfy_launch_flags, and 30s duration budget
- Loopback ComfyUI reachability & UnetLoaderGGUF node availability
- Blender CLI & free disk space
- Exact copy-pasteable minimal next commands (never auto-downloads models or starts servers)
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.comfyui_adapter import check_workflow_deps
from core.tools import find_tool
import probe_env


def _smoke_test_ffmpeg() -> dict:
    ffmpeg = find_tool("ffmpeg")
    ffprobe = find_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        return {
            "ok": False,
            "code": "FFMPEG_OR_FFPROBE_MISSING",
            "fix": "Install FFmpeg (with ffprobe) on PATH: winget install Gyan.FFmpeg (Windows) or brew install ffmpeg (macOS).",
        }
    try:
        r = subprocess.run(
            [
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:d=0.1",
                "-frames:v", "1", "-c:v", "libx264", "-f", "null", "-",
            ],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "code": "FFMPEG_EXEC_ERROR", "detail": str(exc)}
    if r.returncode != 0:
        err = (r.stderr or "").strip()[:240]
        is_win_sandbox = "0x000000000000005c" in err.lower() or r.returncode == 92
        return {
            "ok": False,
            "code": "FFMPEG_SANDBOX_BLOCKED" if is_win_sandbox else "FFMPEG_SMOKE_FAILED",
            "returncode": r.returncode,
            "detail": err,
            "fix": (
                "Run outside restricted Codex Desktop sandbox in a normal PowerShell terminal."
                if is_win_sandbox else
                "Verify ffmpeg binary integrity and PATH permissions."
            ),
        }
    return {"ok": True, "code": "OK", "ffmpeg": ffmpeg, "ffprobe": ffprobe}


def run_doctor(comfy_url: str = "http://127.0.0.1:8188", comfy_dir: str | None = None) -> dict:
    ff = _smoke_test_ffmpeg()
    probe = probe_env.probe_environment(comfy_url=comfy_url, comfy_dir=comfy_dir)
    profile = probe.get("hardware_profile") or {}
    comfy = probe.get("comfyui") or {}
    blender = probe.get("blender") or {}
    native = probe.get("native_media") or {}
    disk = shutil.disk_usage(SKILL_ROOT)
    free_gb = round(disk.free / (1024**3), 2)

    gguf_node_ok = None
    wf_t2v = SKILL_ROOT / "assets" / "workflows" / "wan22_t2v_5b.workflow.json"
    if comfy.get("reachable") and wf_t2v.is_file():
        try:
            wf = json.loads(wf_t2v.read_text(encoding="utf-8"))
            deps = check_workflow_deps(comfy_url, wf, require_gguf=bool(profile.get("requires_gguf")))
            gguf_node_ok = bool(deps.get("has_gguf_loader"))
        except Exception:
            gguf_node_ok = False

    recommendations: list[str] = []
    if not ff["ok"] and ff.get("fix"):
        recommendations.append(ff["fix"])
    if profile.get("requires_gguf") and gguf_node_ok is False:
        recommendations.append(
            "Install ComfyUI-GGUF (UnetLoaderGGUF) and place QuantStack/Wan2.2-TI2V-5B-GGUF Q4 in ComfyUI/models/unet."
        )
    if comfy.get("installed_dirs") and not comfy.get("reachable"):
        flags = " ".join(profile.get("comfy_launch_flags") or [])
        recommendations.append(
            f"Start ComfyUI manually: python main.py --listen 127.0.0.1 --port 8188 {flags}".strip()
        )
    if free_gb < 15.0:
        recommendations.append(f"Low free disk space ({free_gb} GB); recommend >= 15 GB free for video renders.")

    ready = bool(ff["ok"] and probe.get("film_ready"))
    return {
        "product": "ONYX DiscFrame V1",
        "ready_for_film": ready,
        "ffmpeg_smoke": ff,
        "free_disk_gb": free_gb,
        "hardware_tier": profile.get("tier"),
        "requires_gguf": profile.get("requires_gguf"),
        "comfy_launch_flags": profile.get("comfy_launch_flags"),
        "comfyui_reachable": bool(comfy.get("reachable")),
        "has_gguf_loader": gguf_node_ok,
        "blender_installed": bool(blender.get("installed")),
        "verified_hw_encoders": native.get("verified_hw_encoders", []),
        "tts_backends": native.get("tts_backends", []),
        "duration_budget_30s": probe.get("duration_budget_30s"),
        "recommendations": recommendations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comfy-url", default="http://127.0.0.1:8188")
    parser.add_argument("--comfy-dir", default=None)
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report.")
    args = parser.parse_args()

    report = run_doctor(comfy_url=args.comfy_url, comfy_dir=args.comfy_dir)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"=== {report['product']} Pre-Flight Doctor ===")
        print(f"Ready for Film      : {'YES' if report['ready_for_film'] else 'NO'}")
        print(f"FFmpeg Smoke Test   : {report['ffmpeg_smoke']['code']}")
        print(f"Hardware Tier       : {report['hardware_tier']} (requires_gguf={report['requires_gguf']})")
        print(f"ComfyUI Flags       : {' '.join(report['comfy_launch_flags'] or []) or '(default)'}")
        print(f"ComfyUI Reachable   : {report['comfyui_reachable']} (UnetLoaderGGUF={report['has_gguf_loader']})")
        print(f"Blender Installed   : {report['blender_installed']}")
        print(f"Verified HW Encoders: {report['verified_hw_encoders'] or ['libx264 (software fallback)']}")
        print(f"OS-Native TTS       : {report['tts_backends'] or ['none (SRT subtitles only)']}")
        print(f"Free Disk Space     : {report['free_disk_gb']} GB")
        if report["recommendations"]:
            print("Next Steps:")
            for rec in report["recommendations"]:
                print(f"  - {rec}")
    return 0 if report["ready_for_film"] else 1


if __name__ == "__main__":
    sys.exit(main())
