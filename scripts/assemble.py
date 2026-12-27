#!/usr/bin/env python3
"""Local FFmpeg assembly, with optional timed audio stems and atomic delivery.
Manifest: clips (ordered relative files), output, optional audio_bed (legacy
music), audio_tracks [{path, role, gain?, start_s?}], original_gain (default 1).
--reencode normalizes clips to first clip's even size, FPS and stereo 48kHz.
Without it, homogeneous streams only; incompatible clips fail with guidance.
--overwrite explicitly replaces existing output; --dry-run never writes files.
Requires ffmpeg and ffprobe on PATH for real assembly. No shell or network.
"""
import argparse

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

from fractions import Fraction

from core.paths import safe_rel_path as local_path
from core.atomic import staging_dir as staging, atomic_commit_file
from core.tools import find_tool, require_tool


GAINS = {"music": 0.20, "ambience": 0.30, "effects": 0.65, "dialogue": 1.0}


def numeric(value, name, lo, hi):
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f"{name} must be a finite number in [{lo}, {hi}]")
    return float(value)


def parse_manifest(data, base):
    if not isinstance(data, dict) or not isinstance(data.get("clips"), list) or not data["clips"]:
        raise ValueError("manifest requires non-empty clips")
    clips = [local_path(base, p) for p in data["clips"]]
    output = local_path(base, data.get("output", "film.mp4"))
    if output.suffix.lower() != ".mp4":
        raise ValueError("output must be MP4")
    raw_tracks = data.get("audio_tracks", [])
    if not isinstance(raw_tracks, list):
        raise ValueError("audio_tracks must be a list")
    raw_tracks = list(raw_tracks)
    if data.get("audio_bed") is not None:
        raw_tracks.append({"path": data["audio_bed"], "role": "music"})
    tracks = []
    for t in raw_tracks:
        if not isinstance(t, dict) or t.get("role") not in GAINS:
            raise ValueError("each audio track needs path and role: music/ambience/effects/dialogue")
        role = t["role"]
        tracks.append({"path": local_path(base, t.get("path")), "role": role,
                       "gain": numeric(t.get("gain", GAINS[role]), "gain", 0, 4),
                       "start_s": numeric(t.get("start_s", 0), "start_s", 0, 86400)})
    if output in clips or output in [t["path"] for t in tracks]:
        raise ValueError("output cannot overwrite an input")
    return clips, output, tracks, numeric(data.get("original_gain", 1), "original_gain", 0, 4)


def run(cmd):
    r = subprocess.run([str(x) for x in cmd], capture_output=True, text=True, encoding='utf-8', errors='replace', stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError(f"{Path(cmd[0]).stem} failed: {r.stderr[-2500:]}")
    return r.stdout


def probe(path):
    d = json.loads(run([require_tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file,pipe", "-show_streams", "-show_format", "-of", "json", path]))
    v = next((s for s in d.get("streams", []) if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in d.get("streams", []) if s["codec_type"] == "audio"), None)
    return v, a, d.get("format", {})


def duration(v, fmt):
    for x in (v.get("duration"), fmt.get("duration")):
        try:
            n = float(x)
            if math.isfinite(n) and n > 0:
                return n
        except (ValueError, TypeError):
            pass
    raise ValueError("cannot determine positive video duration")


def signature(v, a):
    return (rotation_degrees(v), tuple(v.get(k) for k in ("codec_name", "width", "height", "pix_fmt", "r_frame_rate", "time_base", "sample_aspect_ratio", "profile", "level")),
            None if not a else tuple(a.get(k) for k in ("codec_name", "sample_rate", "channels", "channel_layout", "time_base")))


def ff():
    return [require_tool("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-filter_threads", "1", "-filter_complex_threads", "1"]


def source(path):
    return ["-protocol_whitelist", "file,pipe", "-i", str(path)]


def frame_rate(stream):
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            rate = Fraction(str(stream.get(key)))
        except (ValueError, ZeroDivisionError):
            continue
        if 0 < rate <= 120:
            return rate
    return Fraction(30)


def rotation_degrees(stream):
    """Read the display matrix first, then legacy rotate tags."""
    tags = stream.get("tags")
    value = tags.get("rotate", 0) if isinstance(tags, dict) else 0
    side_data = stream.get("side_data_list")
    if isinstance(side_data, list):
        for item in side_data:
            if isinstance(item, dict) and "rotation" in item:
                value = item["rotation"]
                break
    if isinstance(value, bool):
        return 0
    try:
        degrees = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return degrees % 360 if math.isfinite(degrees) else 0


def display_size(stream):
    # FFmpeg autorotates before applying -vf. Match its display geometry.
    w, h = stream["width"], stream["height"]
    if round(rotation_degrees(stream)) % 180 == 90:
        w, h = h, w
    return max(2, w // 2 * 2), max(2, h // 2 * 2)


def assemble(clips, output, tracks, original_gain, reencode=False, overwrite=False):
    if output.exists() and not overwrite:
        raise FileExistsError(f"output exists: {output}; use --overwrite explicitly")
    for p in clips + [t["path"] for t in tracks]:
        if not p.is_file():
            raise FileNotFoundError(p)
    metadata = [probe(p) for p in clips]
    if any(v is None for v, a, f in metadata):
        raise ValueError("every clip requires a video stream")
    for t in tracks:
        if probe(t["path"])[1] is None:
            raise ValueError(f"no audio stream: {t['path']}")
    if not reencode and any(signature(v, a) != signature(*metadata[0][:2]) for v, a, f in metadata):
        raise ValueError("incompatible video/audio streams; use --reencode to normalize")
    with staging(output.parent) as work:
        staged = []
        if reencode:
            first = metadata[0][0]
            w, h = display_size(first)
            fps = frame_rate(first)
            for i, (clip, (v, a, fmt)) in enumerate(zip(clips, metadata)):
                length = duration(v, fmt)
                target = work / f"clip{i:06d}.mp4"
                cmd = ff() + source(clip)
                if not a:
                    cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
                cmd += ["-map", f"0:{v['index']}", "-map", f"0:{a['index']}" if a else "1:a:0", "-vf",
                        f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}",
                        "-af", "aresample=48000,apad", "-t", str(length), "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", target]
                run(cmd)
                staged.append(target)
        else:
            # Stage local files with safe fixed names. Hardlink when possible, copy otherwise.
            for i, clip in enumerate(clips):
                target = work / f"clip{i:06d}.media"
                try:
                    os.link(clip, target)
                except OSError:
                    shutil.copyfile(clip, target)
                staged.append(target)
        concat = work / "concat.txt"
        concat.write_text("ffconcat version 1.0\n" + "".join(f"file '{p.name}'\n" for p in staged), encoding="utf-8")
        joined = work / "joined.mp4"
        run(ff() + ["-f", "concat", "-safe", "1"] + source(concat) + ["-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", joined])
        v, a, fmt = probe(joined)
        length = duration(v, fmt)
        final = work / "final.mp4"
        if tracks or (a and original_gain != 1):
            cmd = ff() + source(joined)
            filters, labels = [], []
            if a:
                filters.append(f"[0:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={original_gain},apad,atrim=duration={length}[a0]")
                labels.append("[a0]")
            for i, t in enumerate(tracks, 1):
                if t["start_s"] >= length:
                    raise ValueError(f"audio track starts after film ends: {t['path']}")
                cmd += source(t["path"])
                delay = round(t["start_s"] * 1000)
                filters.append(f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={t['gain']},adelay={delay}:all=1,apad,atrim=duration={length}[a{i}]")
                labels.append(f"[a{i}]")
            filters.append("".join(labels) + f"amix=inputs={len(labels)}:duration=longest:normalize=0,alimiter=limit=0.95:level=false:latency=true,atrim=duration={length}[mix]")
            run(cmd + ["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[mix]", "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", final])
        else:
            run(ff() + source(joined) + ["-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-movflags", "+faststart", final])
        # Probe finished artifact before commit; preserve existing output on failure.
        fv, fa, fm = probe(final)
        if fv is None or abs(duration(fv, fm) - length) > 0.25 or ((tracks or a) and fa is None):
            raise RuntimeError("output verification failed")
        if fa is not None:
            try:
                audio_length = duration(fa, {})  # Container duration can hide a short track.
            except ValueError as exc:
                raise RuntimeError("missing audio stream duration") from exc
            if abs(audio_length - duration(fv, fm)) > 0.25:
                raise RuntimeError("output audio/video duration mismatch")
        atomic_commit_file(final, output, overwrite=overwrite)
    return output


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--reencode", action="store_true")
    p.add_argument("--overwrite", action="store_true")
    args = p.parse_args(argv)
    try:
        path = Path(args.manifest).resolve()
        clips, output, tracks, gain = parse_manifest(json.loads(path.read_text(encoding="utf-8")), path.parent)
    except (OSError, ValueError, TypeError) as exc:
        print(f"invalid manifest: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(f"ffmpeg plan: {len(clips)} clips, {len(tracks)} audio tracks, reencode={args.reencode}, output={output}")
        for c in clips:
            print(f"  {c}")
        return 0
    if not all(find_tool(x) for x in ("ffmpeg", "ffprobe")):
        print("ffmpeg and ffprobe required", file=sys.stderr)
        return 1
    try:
        assemble(clips, output, tracks, gain, args.reencode, args.overwrite)
    except (OSError, ValueError, RuntimeError, TypeError, ZeroDivisionError) as exc:
        print(f"assembly failed: {exc}", file=sys.stderr)
        return 1
    print(f"assembled {len(clips)} clip(s) -> {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
