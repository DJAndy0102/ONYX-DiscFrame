#!/usr/bin/env python3
"""Minimal Motion Gate v2 Regression Calibration Suite (F4.6).

Dynamically synthesizes 7 compact reference video samples via local FFmpeg covering:
- Known Pass: real multi-plane camera parallax, restrained close-up performance (allow_low_motion)
- Known Fail: pure static still, static image + rain particle overlay, 14s clip with last 6s frozen
- Dispute / False-Positive Prone: slow horizontal pan (declared vs undeclared), optical zoom (declared vs undeclared)

重要基準聲明（Disclaimer）：
校準集通過率僅代表該批樣本基準，不代表對所有真實影片零誤判。
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from core import motion_gate, orchestrator

DISCLAIMER = "校準集通過率僅代表該批樣本基準，不代表對所有真實影片零誤判。"


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error", *args], check=True)


def build_calibration_samples(work: Path) -> list[dict]:
    plate = work / "plate.png"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:duration=1", "-frames:v", "1", str(plate))

    # 1. Known pass: real multi-plane parallax motion
    c_parallax = work / "01_real_parallax.mp4"
    _ffmpeg(
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=2.5",
        "-f", "lavfi", "-i", "color=c=red:s=56x80:rate=12:duration=2.5",
        "-f", "lavfi", "-i", "color=c=yellow:s=42x42:rate=12:duration=2.5",
        "-filter_complex", "[0:v][1:v]overlay=x='24+75*t':y='45+18*sin(4*t)'[a];[a][2:v]overlay=x='230-65*t':y='30+20*cos(3*t)'",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c_parallax),
    )

    # 2. Known pass: restrained close-up performance (0.15 <= mean_mad < 0.70, declared performance + allow_low_motion)
    c_perf = work / "02_restrained_closeup_performance.mp4"
    _ffmpeg(
        "-loop", "1", "-i", str(plate),
        "-f", "lavfi", "-i", "color=c=white:s=28x28:rate=12:duration=2.5",
        "-filter_complex", "[0:v][1:v]overlay=x='140+6*sin(3*t)':y='80+4*cos(2*t)':shortest=1",
        "-t", "2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c_perf),
    )

    # 3. Known fail: pure static still
    c_static = work / "03_pure_static.mp4"
    _ffmpeg("-loop", "1", "-i", str(plate), "-t", "2.5", "-r", "12", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c_static))

    # 4. Known fail: static + high-frequency rain/particle noise
    c_rain = work / "04_static_plus_rain.mp4"
    _ffmpeg("-loop", "1", "-i", str(plate), "-vf", "noise=alls=22:allf=t+u", "-t", "2.5", "-r", "12", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c_rain))

    # 5. Known fail: 14s video with last 6s frozen (tests elimination of 8s blind spot)
    p_move = work / "_move8.mp4"
    p_still = work / "_move8_end.png"
    p_frz = work / "_frz6.mp4"
    c_14s = work / "05_14s_last_6s_frozen.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=8", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(p_move))
    orchestrator._extract_last_frame(p_move, p_still)
    _ffmpeg("-loop", "1", "-i", str(p_still), "-t", "6", "-r", "12", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(p_frz))
    concat_txt = work / "_c14.txt"
    concat_txt.write_text(f"file '{p_move.name}'\nfile '{p_frz.name}'\n", encoding="utf-8")
    _ffmpeg("-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c_14s))

    # 6. Edge / false-positive prone: slow horizontal pan
    c_pan = work / "06_slow_pan.mp4"
    _ffmpeg(
        "-loop", "1", "-i", str(plate),
        "-vf", "zoompan=z='1.15':x='on*1.2':y='ih/2-(ih/zoom/2)':d=60:s=320x180:fps=24",
        "-t", "2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c_pan),
    )

    # 7. Edge / false-positive prone: optical zoom
    c_zoom = work / "07_optical_zoom.mp4"
    _ffmpeg(
        "-loop", "1", "-i", str(plate),
        "-vf", "zoompan=z='min(zoom+0.004,1.25)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=60:s=320x180:fps=24",
        "-t", "2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c_zoom),
    )

    return [
        {
            "sample_id": "known_pass_real_camera_parallax",
            "category": "known_pass",
            "expected_pass": True,
            "shot": {"shot_id": "s_parallax", "motion_class": "M3_NEURAL_VIDEO", "output_path": c_parallax.name, "provenance": {"backend": "comfyui_http_loopback"}},
        },
        {
            "sample_id": "known_pass_restrained_closeup_performance",
            "category": "known_pass",
            "expected_pass": True,
            "shot": {
                "shot_id": "s_perf", "motion_class": "M3_NEURAL_VIDEO", "output_path": c_perf.name,
                "production_intent": "performance", "allow_low_motion": True, "low_motion_reason": "克制近景微表情表演",
                "provenance": {"backend": "comfyui_http_loopback"},
            },
        },
        {
            "sample_id": "known_fail_pure_static",
            "category": "known_fail",
            "expected_pass": False,
            "shot": {
                "shot_id": "s_static", "motion_class": "M3_NEURAL_VIDEO", "output_path": c_static.name,
                "production_intent": "performance", "allow_low_motion": True, "low_motion_reason": "完全凍結仍須硬阻擋",
                "provenance": {"backend": "comfyui_http_loopback"},
            },
        },
        {
            "sample_id": "known_fail_static_plus_rain",
            "category": "known_fail",
            "expected_pass": False,
            "shot": {"shot_id": "s_rain", "motion_class": "M3_NEURAL_VIDEO", "output_path": c_rain.name, "provenance": {"backend": "comfyui_http_loopback"}},
        },
        {
            "sample_id": "known_fail_14s_tail_6s_frozen",
            "category": "known_fail",
            "expected_pass": False,
            "shot": {"shot_id": "s_14s", "motion_class": "M3_NEURAL_VIDEO", "output_path": c_14s.name, "provenance": {"backend": "comfyui_http_loopback"}},
        },
        {
            "sample_id": "edge_declared_slow_pan",
            "category": "false_positive_prone",
            "expected_pass": True,
            "shot": {"shot_id": "s_pan", "motion_class": "M3_NEURAL_VIDEO", "camera_move": "pan", "output_path": c_pan.name, "provenance": {"backend": "comfyui_http_loopback"}},
        },
        {
            "sample_id": "edge_declared_optical_zoom",
            "category": "false_positive_prone",
            "expected_pass": True,
            "shot": {"shot_id": "s_zoom", "motion_class": "M3_NEURAL_VIDEO", "camera_move": "zoom", "output_path": c_zoom.name, "provenance": {"backend": "comfyui_http_loopback"}},
        },
    ]


def run_calibration() -> dict:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        raise RuntimeError("ffmpeg and ffprobe are required to run qc_calibration")
    with tempfile.TemporaryDirectory() as td:
        work = Path(td).resolve()
        samples = build_calibration_samples(work)
        results = []
        matched = 0
        for item in samples:
            issues, analysis = motion_gate.verify_shot_motion(
                item["shot"], delivery_mode="film", base_dir=work, require_content_check=True
            )
            actual_pass = len(issues) == 0
            ok = actual_pass == item["expected_pass"]
            if ok:
                matched += 1
            results.append({
                "sample_id": item["sample_id"],
                "category": item["category"],
                "expected_pass": item["expected_pass"],
                "actual_pass": actual_pass,
                "matched_expected": ok,
                "verdict": (analysis or {}).get("verdict"),
                "warning": (analysis or {}).get("warning"),
                "metrics": (analysis or {}).get("metrics"),
            })
        return {
            "motion_gate_version": motion_gate.MOTION_GATE_VERSION,
            "disclaimer": DISCLAIMER,
            "total_samples": len(samples),
            "matched_count": matched,
            "all_matched_expected": matched == len(samples),
            "results": results,
        }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON calibration report.")
    args = parser.parse_args(argv)
    report = run_calibration()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Motion Gate Calibration ({report['motion_gate_version']}): {report['matched_count']}/{report['total_samples']} matched")
        print(f"聲明：{report['disclaimer']}")
        for row in report["results"]:
            mark = "OK" if row["matched_expected"] else "MISMATCH"
            print(f"  [{mark}] {row['sample_id']} -> actual_pass={row['actual_pass']} verdict={row['verdict']}")
    return 0 if report["all_matched_expected"] else 1


if __name__ == "__main__":
    sys.exit(main())
