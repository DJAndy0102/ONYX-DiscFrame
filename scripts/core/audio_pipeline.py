#!/usr/bin/env python3
"""Zero-cost OS-native audio, voiceover, and SRT subtitle pipeline for ONYX DiscFrame V1.

Pure Python 3.10+ standard library + OS-native TTS (macOS `say`, Windows PowerShell 5.1
`System.Speech`) + local FFmpeg. Never requires paid APIs or third-party pip packages.
Gracefully skips TTS on headless Linux while still generating accurate SRT subtitles and
mixing any user-supplied BGM/ambient audio tracks.
"""
from pathlib import Path
import shutil
import subprocess
import sys


def _format_srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _shot_spoken_text(shot: dict) -> str:
    for key in ("dialogue", "narration", "voiceover", "subtitle"):
        val = shot.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, list):
            lines = [str(x).strip() for x in val if isinstance(x, str) and x.strip()]
            if lines:
                return " ".join(lines)
    return ""


def synthesize_dialogue_wav(text: str, out_wav: Path, voice: str | None = None, timeout_s: float = 20.0) -> dict:
    """Synthesize a line of dialogue/narration using zero-cost OS-native TTS when available."""
    clean = " ".join(text.split()).strip()
    if not clean:
        return {"ok": False, "backend": "none", "reason": "empty_text"}

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin" and shutil.which("say"):
        tmp_aiff = out_wav.with_suffix(".aiff")
        cmd = ["say", "-o", str(tmp_aiff)]
        if voice:
            cmd += ["-v", voice]
        cmd.append(clean)
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=timeout_s)
            if r.returncode != 0 or not tmp_aiff.is_file():
                return {"ok": False, "backend": "macos_say", "reason": "say_failed"}
            conv = shutil.which("afconvert") or shutil.which("ffmpeg")
            if conv and Path(conv).name == "afconvert":
                r2 = subprocess.run(
                    [conv, "-f", "WAVE", "-d", "LEI16@48000", str(tmp_aiff), str(out_wav)],
                    capture_output=True,
                    timeout=timeout_s,
                )
            elif conv:
                r2 = subprocess.run(
                    [conv, "-y", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(tmp_aiff), "-ar", "48000", "-ac", "2", str(out_wav)],
                    capture_output=True,
                    timeout=timeout_s,
                )
            else:
                return {"ok": False, "backend": "macos_say", "reason": "no_wav_converter"}
            tmp_aiff.unlink(missing_ok=True)
            if r2.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 0:
                return {"ok": True, "backend": "macos_say", "path": str(out_wav)}
            return {"ok": False, "backend": "macos_say", "reason": "convert_failed"}
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ok": False, "backend": "macos_say", "reason": str(exc)}

    if sys.platform == "win32":
        # Prefer Windows PowerShell 5.1 (powershell.exe) because System.Speech is built-in there.
        ps = shutil.which("powershell.exe") or shutil.which("powershell")
        if ps:
            escaped = clean.replace("'", "''")
            out_str = str(out_wav.resolve()).replace("'", "''")
            voice_stmt = f"$s.SelectVoice('{voice.replace(chr(39), chr(39)*2)}');" if voice else ""
            script = (
                "Add-Type -AssemblyName System.Speech;"
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                f"{voice_stmt}"
                f"$s.SetOutputToWaveFile('{out_str}');"
                f"$s.Speak('{escaped}');"
                "$s.Dispose();"
            )
            try:
                r = subprocess.run([ps, "-NoProfile", "-Command", script], capture_output=True, timeout=timeout_s)
                if r.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 0:
                    return {"ok": True, "backend": "windows_sapi_powershell", "path": str(out_wav)}
                return {"ok": False, "backend": "windows_sapi_powershell", "reason": "sapi_failed"}
            except (OSError, subprocess.SubprocessError) as exc:
                return {"ok": False, "backend": "windows_sapi_powershell", "reason": str(exc)}

    return {"ok": False, "backend": "unavailable", "reason": "no_os_native_tts_on_platform"}


def build_subtitles_srt(shots: list[dict], shot_records: list[dict], out_srt: Path) -> Path | None:
    """Write an honest SRT subtitle file aligned to each shot's actual rendered duration."""
    by_id = {str(r.get("shot_id")): r for r in shot_records}
    entries: list[str] = []
    cursor = 0.0
    cue_idx = 0
    for shot in shots:
        sid = str(shot.get("shot_id") or "")
        rec = by_id.get(sid)
        dur = float(rec.get("actual_duration_s") or shot.get("duration_s") or 4.0) if rec else float(shot.get("duration_s") or 4.0)
        text = _shot_spoken_text(shot)
        if text:
            cue_idx += 1
            start = cursor + 0.05
            end = max(start + 0.4, cursor + dur - 0.05)
            entries.append(f"{cue_idx}\n{_format_srt_time(start)} --> {_format_srt_time(end)}\n{text}\n")
        cursor += dur
    if not entries:
        return None
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    out_srt.write_text("\n".join(entries), encoding="utf-8")
    return out_srt


def _measured_clip_duration(work_dir: Path, rec: dict | None, fallback_s: float) -> float:
    """Measure real rendered clip duration via ffprobe when available so audio offsets never overshoot."""
    if rec and rec.get("output_path"):
        clip_path = work_dir / str(rec["output_path"])
        if clip_path.is_file():
            try:
                import assemble
                v, _a, fmt = assemble.probe(clip_path)
                if v is not None:
                    d = float(assemble.duration(v, fmt))
                    if d > 0:
                        return d
            except Exception:
                pass
    if rec and rec.get("actual_duration_s"):
        return float(rec["actual_duration_s"])
    return float(fallback_s)


def prepare_audio_tracks(
    shots: list[dict],
    shot_records: list[dict],
    work_dir: Path,
    bgm_path: Path | None = None,
    tts_fn=None,
) -> tuple[list[dict], Path | None, dict]:
    """Generate OS-native dialogue tracks, honest SRT subtitles, and ducked BGM for assemble.py."""
    synth = tts_fn or synthesize_dialogue_wav
    by_id = {str(r.get("shot_id")): r for r in shot_records}
    measured_durs = [
        _measured_clip_duration(work_dir, by_id.get(str(s.get("shot_id") or "")), float(s.get("duration_s") or 4.0))
        for s in shots
    ]
    total_len = sum(measured_durs)
    tracks: list[dict] = []
    tts_generated = 0
    tts_skipped = 0
    cursor = 0.0

    for idx, (shot, dur) in enumerate(zip(shots, measured_durs), 1):
        sid = str(shot.get("shot_id") or f"s{idx:02d}")
        text = _shot_spoken_text(shot)
        if text and total_len > 0.1:
            wav_path = work_dir / "_runtime_audio" / f"{idx:03d}_{sid}_vo.wav"
            res = synth(text, wav_path, voice=shot.get("voice"))
            if res.get("ok") and wav_path.is_file():
                safe_start = round(min(cursor, max(0.0, total_len - 0.1)), 3)
                tracks.append({"path": wav_path, "start_s": safe_start, "gain": 1.0})
                tts_generated += 1
            else:
                tts_skipped += 1
        cursor += dur

    has_dialogue = tts_generated > 0
    bgm_included = False
    if bgm_path and Path(bgm_path).is_file():
        tracks.append({
            "path": Path(bgm_path),
            "start_s": 0.0,
            "gain": 0.22 if has_dialogue else 0.65,
        })
        bgm_included = True

    srt_path = build_subtitles_srt(shots, shot_records, work_dir / "film_master.srt")
    summary = {
        "tts_generated": tts_generated,
        "tts_skipped": tts_skipped,
        "bgm_included": bgm_included,
        "subtitles_generated": bool(srt_path),
        "track_count": len(tracks),
    }
    return tracks, srt_path, summary
