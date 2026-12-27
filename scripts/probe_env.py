#!/usr/bin/env python3
"""Deep local hardware & video-backend capability prober (V1, zero third-party deps).

Discovers GPUs (NVIDIA CUDA / AMD ROCm / Windows WMI + live ComfyUI VRAM override),
multi-environment PyTorch (system Python, ComfyUI python_embeded, venv/Conda),
running or installed ComfyUI instances (strictly loopback 127.0.0.1/localhost) including
live /object_info model lists, HuggingFace video cache, WanGP, Diffusers, Blender CLI,
WSL2/Docker, and FFmpeg — then emits hardware-adaptive inference profiles and
`minimal_run_plans` for fresh machines.

Never contacts external internet hosts, installs packages, or downloads weights.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core.budget_planner import plan_duration_budget
from core.hardware_profiles import select_hardware_profile
from core.tools import find_tool, system_tool

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
VIDEO_MODEL_KEYWORDS = (
    "wan2.2", "wan2_2", "wan22", "wan2.1", "wan21",
    "ltx-2", "ltx2", "ltxv", "ltx_video",
    "hunyuan", "framepack", "cogvideo", "skyreels", "mochi",
)
IMAGE_MODEL_KEYWORDS = ("flux", "sdxl", "z-image", "z_image", "sd3", "qwen-image")


def _is_loopback_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in LOOPBACK_HOSTS
    except ValueError:
        return False


def _run_cmd(cmd: list[str], timeout: float = 4.0) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return -1, ""


def _physical_ram_mib() -> int | None:
    try:
        if sys.platform == "win32":
            status = (ctypes.c_ulonglong * 8)()
            status[0] = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status[1] // 1048576)
        elif hasattr(os, "sysconf"):
            ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
            return int(ram // 1048576) if ram > 0 else None
    except (OSError, ValueError, AttributeError):
        pass
    return None


def detect_gpus() -> list[dict]:
    """Detect NVIDIA and AMD GPUs without requiring torch or third-party packages."""
    gpus: list[dict] = []
    seen: set[str] = set()

    nvidia_smi = find_tool("nvidia-smi")
    if nvidia_smi:
        rc, out = _run_cmd([
            nvidia_smi,
            "--query-gpu=name,memory.total",
            "--format=csv,noheader,nounits",
        ])
        if rc == 0 and out:
            for line in out.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if parts:
                    name = parts[0]
                    vram_mib = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
                    key = name.lower()
                    if key not in seen:
                        seen.add(key)
                        gpus.append({
                            "vendor": "nvidia",
                            "name": name,
                            "vram_mib": vram_mib,
                            "backend_hint": "cuda",
                            "source": "nvidia-smi",
                        })

    rocm_smi = find_tool("rocm-smi")
    if rocm_smi:
        rc, out = _run_cmd([rocm_smi, "--showproductname", "--showmeminfo", "vram", "--json"])
        if rc == 0 and out:
            try:
                data = json.loads(out)
                for _card, info in data.items():
                    if not isinstance(info, dict):
                        continue
                    name = info.get("Card Series") or info.get("Card model") or "AMD ROCm GPU"
                    total_b = info.get("VRAM Total Memory (B)")
                    vram_mib = int(total_b) // 1048576 if str(total_b).isdigit() else None
                    key = str(name).lower()
                    if key not in seen:
                        seen.add(key)
                        gpus.append({
                            "vendor": "amd",
                            "name": str(name),
                            "vram_mib": vram_mib,
                            "backend_hint": "rocm",
                            "source": "rocm-smi",
                        })
            except json.JSONDecodeError:
                pass

    if sys.platform == "win32":
        ps = system_tool("powershell")
        if ps:
            rc, out = _run_cmd([
                ps, "-NoProfile", "-Command",
                "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json -Compress",
            ], timeout=6.0)
            if rc == 0 and out:
                try:
                    parsed = json.loads(out)
                    items = parsed if isinstance(parsed, list) else [parsed]
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        name = str(item.get("Name") or "").strip()
                        if not name or name.lower() in seen:
                            continue
                        low = name.lower()
                        vendor = "nvidia" if "nvidia" in low else ("amd" if ("amd" in low or "radeon" in low) else "other")
                        if vendor == "other":
                            continue
                        raw_ram = item.get("AdapterRAM")
                        raw_vram_mib = int(raw_ram) // 1048576 if isinstance(raw_ram, int) and raw_ram > 0 else None
                        is_32bit_cap = bool(raw_vram_mib and 4094 <= raw_vram_mib <= 4096)
                        vram_mib = None if is_32bit_cap else raw_vram_mib
                        vram_note = "win32_32bit_cap_check_torch_or_comfy" if is_32bit_cap else "reported"
                        seen.add(low)
                        gpus.append({
                            "vendor": vendor,
                            "name": name,
                            "vram_mib": vram_mib,
                            "vram_note": vram_note,
                            "backend_hint": "cuda" if vendor == "nvidia" else "rocm_windows_or_wsl2",
                            "source": "win32_cim",
                        })
                except json.JSONDecodeError:
                    pass

    return gpus


def _candidate_pythons(comfy_dirs: list[Path] | None = None) -> list[str]:
    candidates: list[str] = [sys.executable]
    for root in (comfy_dirs or []):
        for rel in (
            root.parent / "python_embeded" / "python.exe",
            root / "venv" / "Scripts" / "python.exe",
            root / ".venv" / "Scripts" / "python.exe",
            root / "venv" / "bin" / "python",
            root / ".venv" / "bin" / "python",
        ):
            if rel.is_file():
                candidates.append(str(rel))
    seen: set[str] = set()
    unique: list[str] = []
    for c in candidates:
        key = c.lower()
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique[:5]


def probe_pytorch(comfy_dirs: list[Path] | None = None) -> dict:
    """Check active Python and local ComfyUI/venv interpreters for torch (CUDA/ROCm) and diffusers."""
    code = (
        "import importlib.util, json\n"
        "has_diffusers = importlib.util.find_spec('diffusers') is not None\n"
        "try:\n"
        "  import torch\n"
        "  cuda_ok = bool(torch.cuda.is_available())\n"
        "  dev = torch.cuda.get_device_name(0) if cuda_ok else None\n"
        "  vram = int(torch.cuda.get_device_properties(0).total_memory // 1048576) if cuda_ok else None\n"
        "  print(json.dumps({'installed': True, 'version': torch.__version__, "
        "'cuda_available': cuda_ok, 'hip': getattr(torch.version, 'hip', None), "
        "'device': dev, 'vram_mib': vram, 'diffusers_installed': has_diffusers}))\n"
        "except Exception as e:\n"
        "  print(json.dumps({'installed': False, 'error': type(e).__name__, 'diffusers_installed': has_diffusers}))\n"
    )
    best: dict = {"installed": False, "diffusers_installed": False, "python_executable": sys.executable}
    for py in _candidate_pythons(comfy_dirs):
        rc, out = _run_cmd([py, "-c", code], timeout=25.0)
        if rc == 0 and out:
            try:
                info = json.loads(out.splitlines()[-1])
                info["python_executable"] = py
                if info.get("installed") and info.get("cuda_available"):
                    return info
                if info.get("installed") and not best.get("installed"):
                    best = info
                elif info.get("diffusers_installed") and not best.get("diffusers_installed"):
                    best["diffusers_installed"] = True
            except json.JSONDecodeError:
                continue
    return best


def _find_comfyui_dirs(extra_dir: str | None = None) -> list[Path]:
    candidates: list[Path] = []
    if extra_dir:
        candidates.append(Path(extra_dir).expanduser())
    env_dir = os.environ.get("COMFYUI_DIR")
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    home = Path.home()
    candidates.extend([
        home / "ComfyUI",
        home / "ComfyUI_windows_portable" / "ComfyUI",
        Path("C:/ComfyUI"),
        Path("C:/ComfyUI_windows_portable/ComfyUI"),
        Path("D:/ComfyUI"),
        Path("D:/ComfyUI_windows_portable/ComfyUI"),
    ])
    found: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        try:
            rp = p.resolve()
        except OSError:
            continue
        key = str(rp).lower()
        if key not in seen and rp.is_dir() and (rp / "main.py").is_file() and (rp / "models").is_dir():
            seen.add(key)
            found.append(rp)
    return found


def _scan_comfy_models(comfy_dirs: list[Path]) -> dict:
    video_models: list[str] = []
    image_models: list[str] = []
    subdirs = ("diffusion_models", "unet", "checkpoints")
    for root in comfy_dirs:
        models_dir = root / "models"
        for sub in subdirs:
            d = models_dir / sub
            if not d.is_dir():
                continue
            try:
                for p in d.rglob("*"):
                    if not p.is_file() or p.suffix.lower() not in (".gguf", ".safetensors", ".ckpt", ".pt"):
                        continue
                    low = p.name.lower()
                    rel = f"{sub}/{p.name}"
                    if any(k in low for k in VIDEO_MODEL_KEYWORDS):
                        video_models.append(rel)
                    elif any(k in low for k in IMAGE_MODEL_KEYWORDS):
                        image_models.append(rel)
            except OSError:
                continue
    return {
        "video_models": sorted(set(video_models))[:40],
        "image_models": sorted(set(image_models))[:40],
    }


def _extract_live_comfy_models(obj_info: dict) -> list[str]:
    """Extract live model filenames reported by ComfyUI /object_info loaders."""
    found: list[str] = []
    loader_fields = (
        ("UNETLoader", "unet_name"),
        ("UnetLoaderGGUF", "unet_name"),
        ("CheckpointLoaderSimple", "ckpt_name"),
    )
    for cls_name, field in loader_fields:
        spec = obj_info.get(cls_name)
        if not isinstance(spec, dict):
            continue
        req = (spec.get("input") or {}).get("required") or {}
        choices = req.get(field)
        if isinstance(choices, list) and choices and isinstance(choices[0], list):
            for name in choices[0]:
                if isinstance(name, str) and any(k in name.lower() for k in VIDEO_MODEL_KEYWORDS):
                    found.append(name)
    return sorted(set(found))[:40]


def _probe_comfy_endpoint(url: str) -> dict | None:
    if not _is_loopback_url(url):
        return None
    base = url.rstrip("/")
    try:
        req = urllib.request.Request(f"{base}/system_stats", method="GET")
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            if resp.status != 200:
                return None
            stats = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None

    live_models: list[str] = []
    node_count = 0
    try:
        req2 = urllib.request.Request(f"{base}/object_info", method="GET")
        with urllib.request.urlopen(req2, timeout=3.0) as resp2:
            if resp2.status == 200:
                obj_info = json.loads(resp2.read().decode("utf-8", errors="replace"))
                if isinstance(obj_info, dict):
                    node_count = len(obj_info)
                    live_models = _extract_live_comfy_models(obj_info)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        pass

    devices = stats.get("devices") or []
    vram_total_mib = None
    if isinstance(devices, list):
        totals = [
            int(d["vram_total"]) // 1048576
            for d in devices
            if isinstance(d, dict) and isinstance(d.get("vram_total"), (int, float)) and d["vram_total"] > 0
        ]
        if totals:
            vram_total_mib = max(totals)

    return {
        "url": base,
        "device_stats": devices,
        "vram_total_mib": vram_total_mib,
        "node_count": node_count,
        "live_video_models": live_models,
    }


def probe_comfyui(comfy_url: str = "http://127.0.0.1:8188", comfy_dir: str | None = None) -> dict:
    """Probe local ComfyUI HTTP server (loopback only) and local model directories."""
    result: dict = {
        "url": comfy_url,
        "reachable": False,
        "installed_dirs": [],
        "video_models": [],
        "live_video_models": [],
        "image_models": [],
        "device_stats": None,
        "vram_total_mib": None,
        "node_count": 0,
    }
    dirs = _find_comfyui_dirs(comfy_dir)
    result["installed_dirs"] = [str(d) for d in dirs]
    models = _scan_comfy_models(dirs)
    result["video_models"] = models["video_models"]
    result["image_models"] = models["image_models"]

    if not _is_loopback_url(comfy_url):
        result["warning"] = "NON_LOOPBACK_URL_BLOCKED"
        return result

    live = _probe_comfy_endpoint(comfy_url)
    if live:
        result["reachable"] = True
        result["url"] = live["url"]
        result["device_stats"] = live["device_stats"]
        result["vram_total_mib"] = live["vram_total_mib"]
        result["node_count"] = live["node_count"]
        result["live_video_models"] = live["live_video_models"]
        if live["live_video_models"]:
            result["video_models"] = sorted(set(result["video_models"] + live["live_video_models"]))[:40]
    return result


def probe_other_local_engines() -> dict:
    """Discover alternative local video/3D/model resources (WanGP, HF cache, Manim, Godot)."""
    home = Path.home()
    wangp_candidates = [
        Path(os.environ["WANGP_DIR"]).expanduser() if os.environ.get("WANGP_DIR") else None,
        home / "WanGP",
        Path("C:/WanGP"),
        Path("D:/WanGP"),
    ]
    wangp_dirs = []
    for p in wangp_candidates:
        if p and p.is_dir() and (p / "wgp.py").is_file():
            wangp_dirs.append(str(p.resolve()))

    hf_root = Path(os.environ.get("HF_HOME") or (home / ".cache" / "huggingface")).expanduser() / "hub"
    hf_video_repos: list[str] = []
    if hf_root.is_dir():
        try:
            for item in hf_root.iterdir():
                if item.is_dir() and any(k in item.name.lower() for k in VIDEO_MODEL_KEYWORDS):
                    hf_video_repos.append(item.name)
        except OSError:
            pass

    return {
        "wangp_dirs": sorted(set(wangp_dirs)),
        "hf_cached_video_repos": sorted(set(hf_video_repos))[:20],
        "extra_clis": {
            name: bool(find_tool(name))
            for name in ("manim", "godot", "ollama", "huggingface-cli")
        },
    }



def probe_native_media() -> dict:
    """Detect zero-cost OS-native TTS, FFmpeg hardware encoders, local browsers, and HyperFrames CLI."""
    tts_backends: list[str] = []
    if sys.platform == "darwin" and system_tool("say"):
        tts_backends.append("macos_say")
    elif sys.platform == "win32" and system_tool("powershell"):
        tts_backends.append("windows_sapi_powershell")

    listed_hw_encoders: list[str] = []
    verified_hw_encoders: list[str] = []
    ffmpeg_exe = find_tool("ffmpeg")
    if ffmpeg_exe:
        rc, out = _run_cmd([ffmpeg_exe, "-hide_banner", "-encoders"], timeout=5.0)
        if rc == 0 and out:
            for enc in ("h264_amf", "h264_nvenc", "h264_qsv", "h264_videotoolbox"):
                if enc in out:
                    listed_hw_encoders.append(enc)
                    s_rc, _ = _run_cmd(
                        [
                            ffmpeg_exe, "-nostdin", "-hide_banner", "-loglevel", "error",
                            "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                            "-frames:v", "1", "-c:v", enc, "-f", "null", "-",
                        ],
                        timeout=3.0,
                    )
                    if s_rc == 0:
                        verified_hw_encoders.append(enc)

    browsers: list[str] = []
    for cand in ("chrome", "google-chrome", "chromium", "chromium-browser", "msedge"):
        p = find_tool(cand)
        if p:
            browsers.append(p)
    if sys.platform == "win32":
        for wp in (
            Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
            Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
            Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
        ):
            if wp.is_file() and str(wp) not in browsers:
                browsers.append(str(wp))
    elif sys.platform == "darwin":
        for mp in (
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ):
            if mp.is_file() and str(mp) not in browsers:
                browsers.append(str(mp))

    hf_exe = find_tool("hyperframes", launchers=True)
    return {
        "tts_backends": tts_backends,
        "ffmpeg_hw_encoders": verified_hw_encoders,
        "listed_hw_encoders": listed_hw_encoders,
        "verified_hw_encoders": verified_hw_encoders,
        "browsers": browsers[:4],
        "hyperframes_cli": {"installed": bool(hf_exe), "path": hf_exe},
    }


def probe_blender() -> dict:
    """Detect local Blender executable on PATH or common Windows install locations."""
    exe = find_tool("blender")
    if not exe and sys.platform == "win32":
        base = Path("C:/Program Files/Blender Foundation")
        if base.is_dir():
            matches = sorted(base.glob("Blender */blender.exe"), reverse=True)
            if matches:
                exe = str(matches[0])
    if not exe:
        return {"installed": False, "path": None, "version": None}
    rc, out = _run_cmd([exe, "--version"], timeout=5.0)
    ver = out.splitlines()[0].strip() if rc == 0 and out else None
    return {"installed": True, "path": exe, "version": ver}


def build_minimal_run_plans(
    gpus: list[dict],
    max_vram_mib: int | None,
    comfy: dict,
    blender: dict,
    system: str,
) -> list[dict]:
    """Generate concrete, hardware-matched Minimum Viable Execution Plans for fresh machines."""
    plans: list[dict] = []
    vendors = {g.get("vendor") for g in gpus}
    has_nvidia = "nvidia" in vendors
    has_amd = "amd" in vendors
    is_win = system.lower().startswith("win")
    vram_gb = (max_vram_mib / 1024.0) if max_vram_mib else None

    # 1. Local Neural Video (M3) minimal plan when a discrete GPU is present
    if has_nvidia or has_amd:
        if comfy.get("installed_dirs") and not comfy.get("reachable"):
            plans.append({
                "plan_id": "start_existing_comfyui",
                "title": "Start existing local ComfyUI server",
                "motion_class": "M3_NEURAL_VIDEO",
                "download_size_gb": 0.0 if comfy.get("video_models") else 6.1,
                "cost": "$0 (local GPU)",
                "license": "Apache-2.0 (Wan 2.2 TI2V-5B)",
                "install_hint": (
                    f"Start ComfyUI at {comfy['installed_dirs'][0]} on 127.0.0.1:8188"
                    + (" (--lowvram --disable-pinned-memory for AMD ROCm)" if has_amd else "")
                    + " or pass --auto-start-comfyui to director.py --render"
                ),
                "why_this_fits": "ComfyUI is already installed on this machine; starting it unlocks zero-MCP M3 neural video.",
            })
        elif has_amd:
            plans.append({
                "plan_id": "minimal_local_m3_amd",
                "title": "Minimal local AI video for AMD GPU (ComfyUI + ROCm 7.2/WSL2 + Wan 2.2 TI2V-5B)",
                "motion_class": "M3_NEURAL_VIDEO",
                "download_size_gb": 6.1,
                "cost": "$0 (local GPU)",
                "license": "Apache-2.0 (Wan 2.2 TI2V-5B)",
                "install_hint": "Install ComfyUI with AMD PyTorch on Windows 7.2 (ROCm 7.2) or WSL2 ROCm, then download Wan 2.2 TI2V-5B Q4 (~6.1 GB).",
                "why_this_fits": "Matches detected AMD GPU; Wan 2.2 TI2V-5B runs 720p/24fps on 16GB VRAM with Apache-2.0 commercial rights.",
            })
        elif has_nvidia:
            is_low_vram = (vram_gb is not None and vram_gb <= 10.0)
            plans.append({
                "plan_id": "minimal_local_m3_nvidia",
                "title": (
                    "Minimal local AI video for 8GB NVIDIA GPU (ComfyUI Portable + Wan 2.2 TI2V-5B Q4)"
                    if is_low_vram else
                    "Minimal local AI video for NVIDIA GPU (ComfyUI Portable + Wan 2.2)"
                ),
                "motion_class": "M3_NEURAL_VIDEO",
                "download_size_gb": 6.1,
                "cost": "$0 (local GPU)",
                "license": "Apache-2.0 (Wan 2.2 TI2V-5B)",
                "install_hint": "Install ComfyUI Windows Portable (or WanGP headless) + Wan 2.2 TI2V-5B Q4_K_M (~6.1 GB total). Expect ~2-3 min per 5s clip at 480p-720p.",
                "why_this_fits": "Tailored for consumer 6-8GB+ NVIDIA VRAM without hitting OOM or paid API fees.",
            })
            if vram_gb is None or (6.0 <= vram_gb <= 12.0):
                plans.append({
                    "plan_id": "optional_framepack_nvidia_long_shot",
                    "title": "Optional long-shot engine for 6-12GB NVIDIA RTX 30/40/50 (FramePack)",
                    "motion_class": "M3_NEURAL_VIDEO",
                    "download_size_gb": 12.0,
                    "cost": "$0 (local NVIDIA GPU)",
                    "license": "Apache-2.0 (FramePack code; verify base model weights license)",
                    "install_hint": "Install FramePack locally for constant-VRAM 30-60s @ 30fps generation on RTX 30/40/50 laptops/desktops.",
                    "why_this_fits": "Avoids stitching many 2-3s short clips on 8GB NVIDIA GPUs when long continuous shots are needed.",
                })

    # 2. Ultra-lightweight local 3D engine (M2) — works even on CPU-only laptops!
    if not blender.get("installed"):
        plans.append({
            "plan_id": "minimal_local_m2_blender",
            "title": "Fastest lightweight local engine: Blender Headless 3D (~350 MB, no multi-GB AI weights)",
            "motion_class": "M2_3D_RENDER",
            "download_size_gb": 0.35,
            "cost": "$0 (local CPU/GPU)",
            "license": "GPL (rendered films belong 100% to creator)",
            "install_hint": "winget install BlenderFoundation.Blender" if is_win else "Install blender via OS package manager",
            "why_this_fits": "Works on any PC (including CPU-only laptops) and immediately unlocks real 3D camera, lighting, and skeletal animation.",
        })

    # 3. Zero-local-install cloud GPU / API option
    plans.append({
        "plan_id": "zero_install_cloud_m3",
        "title": "Zero local install: Free Cloud GPU (Kaggle 30h/wk / Colab T4) or authorized Cloud Video API",
        "motion_class": "M3_NEURAL_VIDEO",
        "download_size_gb": 0.0,
        "cost": "$0 (free cloud quota) or user-approved API budget",
        "license": "Depends on chosen model/provider terms",
        "install_hint": "Run Wan 2.2 / ComfyUI on Kaggle/Colab T4 or connect an authorized host video API.",
        "why_this_fits": "Requires zero local disk space or GPU setup; ideal for ordinary laptops or fast 1080p turnaround.",
    })

    return plans


def probe_environment(comfy_url: str = "http://127.0.0.1:8188", comfy_dir: str | None = None) -> dict:
    """Run full local capability probe and return structured routing recommendations."""
    gpus = detect_gpus()
    comfy = probe_comfyui(comfy_url=comfy_url, comfy_dir=comfy_dir)
    comfy_paths = [Path(d) for d in comfy.get("installed_dirs", [])]
    torch_info = probe_pytorch(comfy_dirs=comfy_paths)
    blender = probe_blender()
    other_engines = probe_other_local_engines()
    native_media = probe_native_media()
    sys_name = platform.system()
    ram_mib = _physical_ram_mib()
    tools = {
        name: bool(find_tool(name))
        for name in ("ffmpeg", "ffprobe", "node", "git", "docker", "wsl")
    }
    tools["blender"] = blender["installed"]

    vram_candidates = [g["vram_mib"] for g in gpus if isinstance(g.get("vram_mib"), int)]
    if isinstance(torch_info.get("vram_mib"), int):
        vram_candidates.append(torch_info["vram_mib"])
    if isinstance(comfy.get("vram_total_mib"), int):
        vram_candidates.append(comfy["vram_total_mib"])
    max_vram_mib = max(vram_candidates) if vram_candidates else None

    available_backends: list[str] = []
    if comfy["reachable"]:
        available_backends.append("comfyui_http_loopback")
    if blender["installed"]:
        available_backends.append("blender_headless_cli")
    if native_media["hyperframes_cli"]["installed"]:
        available_backends.append("hyperframes_webgl_cli")
    if other_engines["wangp_dirs"]:
        available_backends.append("wangp_local_cli")
    if torch_info.get("diffusers_installed") and torch_info.get("cuda_available"):
        available_backends.append("diffusers_python_local")
    if tools["ffmpeg"] and tools["ffprobe"]:
        available_backends.append("ffmpeg_animatic_preview")

    missing_to_unlock_m3: list[str] = []
    if not comfy["reachable"]:
        if comfy["installed_dirs"]:
            missing_to_unlock_m3.append(
                f"ComfyUI is installed at {comfy['installed_dirs'][0]} but server is not listening on {comfy_url}. "
                "Start ComfyUI manually or pass --auto-start-comfyui to director.py --render."
            )
        else:
            missing_to_unlock_m3.append(
                "No running local ComfyUI server detected on loopback (127.0.0.1:8188)."
            )
    if comfy["installed_dirs"] and not comfy["video_models"]:
        missing_to_unlock_m3.append(
            "No local open-source video weights detected (e.g. Wan 2.2 TI2V-5B Q4 ~6.1GB Apache-2.0 or LTX-2.3). Ask user before downloading."
        )

    if comfy["reachable"]:
        recommended = "M3_NEURAL_VIDEO"
        film_ready = True
    elif blender["installed"]:
        recommended = "M2_3D_RENDER"
        film_ready = True
    else:
        recommended = "M1_ANIMATIC_STILLS"
        film_ready = False

    hardware_profile = select_hardware_profile(
        gpus=gpus,
        max_vram_mib=max_vram_mib,
        physical_ram_mib=ram_mib,
        comfy=comfy,
        blender=blender,
        system=sys_name,
    )
    minimal_run_plans = build_minimal_run_plans(
        gpus=gpus,
        max_vram_mib=max_vram_mib,
        comfy=comfy,
        blender=blender,
        system=sys_name,
    )

    return {
        "system": sys_name,
        "cpus": os.cpu_count(),
        "physical_ram_mib": ram_mib,
        "gpus": gpus,
        "max_vram_mib": max_vram_mib,
        "pytorch": torch_info,
        "comfyui": comfy,
        "blender": blender,
        "other_local_engines": other_engines,
        "native_media": native_media,
        "tools": tools,
        "available_backends": available_backends,
        "hardware_profile": hardware_profile,
        "duration_budget_30s": plan_duration_budget(30.0, hardware_profile),
        "recommended_motion_class": recommended,
        "film_ready": film_ready,
        "motion_gate_status": "READY_FOR_FILM" if film_ready else "BLOCKED_NO_VIDEO_BACKEND",
        "missing_to_unlock_m3": missing_to_unlock_m3,
        "minimal_run_plans": minimal_run_plans,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comfy-url", default="http://127.0.0.1:8188", help="Loopback ComfyUI URL.")
    parser.add_argument("--comfy-dir", default=None, help="Optional local ComfyUI installation directory.")
    args = parser.parse_args()
    report = probe_environment(comfy_url=args.comfy_url, comfy_dir=args.comfy_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
