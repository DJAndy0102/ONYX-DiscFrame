#!/usr/bin/env python3
"""Zero-cost OS-native audio, voiceover, and SRT subtitle pipeline for ONYX DiscFrame V1.

Pure Python 3.10+ standard library + OS-native TTS (macOS `say`, Windows PowerShell 5.1
`System.Speech`) + local FFmpeg. Never requires paid APIs or third-party pip packages.
Gracefully skips TTS on headless Linux while still generating accurate SRT subtitles and
mixing any user-supplied BGM/ambient audio tracks.
"""
from pathlib import Path
import os
import subprocess
import sys

from core.paths import safe_rel_path, shot_file
from core.tools import find_tool, system_tool

# Constant. Text, voice and output path are passed as environment values.
_WINDOWS_TTS_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "Add-Type -AssemblyName System.Speech;"
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "if ($env:ONYX_TTS_VOICE) { $s.SelectVoice($env:ONYX_TTS_VOICE) };"
    "$s.SetOutputToWaveFile($env:ONYX_TTS_OUT);"
    "$s.Speak($env:ONYX_TTS_TEXT);"
    "$s.Dispose();"
)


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

    # A NUL cannot be passed to any program or file name.
    if not isinstance(voice or "", str) or any("\0" in v for v in (clean, voice or "", str(out_wav))):
        return {"ok": False, "backend": "none", "reason": "invalid_characters"}

    try:
        out_wav = out_wav.resolve()
        out_wav.parent.mkdir(parents=True, exist_ok=True)
    except ValueError:  # Half of a surrogate pair: no file can have this name.
        return {"ok": False, "backend": "none", "reason": "invalid_characters"}
    say = system_tool("say") if sys.platform == "darwin" else None
    if say:
        tmp_aiff = out_wav.with_suffix(".aiff")
        cmd = [say, "-o", str(tmp_aiff)]
        if voice:
            cmd += ["-v", voice]
        cmd += ["-f", "-"]
        try:
            r = subprocess.run(cmd, input=clean.encode("utf-8"), capture_output=True, timeout=timeout_s)
            if r.returncode != 0 or not tmp_aiff.is_file():
                return {"ok": False, "backend": "macos_say", "reason": "say_failed"}
            conv = system_tool("afconvert") or find_tool("ffmpeg")
            if conv and Path(conv).name == "afconvert":
                r2 = subprocess.run(
                    [conv, "-f", "WAVE", "-d", "LEI16@48000", str(tmp_aiff), str(out_wav)],
                    capture_output=True,
                    timeout=timeout_s,
                )
            elif conv:
                r2 = subprocess.run(
                    [conv, "-y", "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file,pipe", "-i", str(tmp_aiff), "-ar", "48000", "-ac", "2", str(out_wav)],
                    capture_output=True,
                    timeout=timeout_s,
                )
            else:
                return {"ok": False, "backend": "macos_say", "reason": "no_wav_converter"}
            tmp_aiff.unlink(missing_ok=True)
            if r2.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 0:
                return {"ok": True, "backend": "macos_say", "path": str(out_wav)}
            return {"ok": False, "backend": "macos_say", "reason": "convert_failed"}
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {"ok": False, "backend": "macos_say", "reason": str(exc)}

    if sys.platform == "win32":
        # Prefer Windows PowerShell 5.1 (powershell.exe) because System.Speech is built-in there.
        ps = system_tool("powershell")
        if ps:
            env = {**os.environ, "ONYX_TTS_TEXT": clean, "ONYX_TTS_OUT": str(out_wav),
                   "ONYX_TTS_VOICE": voice or ""}
            try:
                r = subprocess.run([ps, "-NoProfile", "-Command", _WINDOWS_TTS_SCRIPT], env=env, capture_output=True, timeout=timeout_s)
                if r.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 0:
                    return {"ok": True, "backend": "windows_sapi_powershell", "path": str(out_wav)}
                return {"ok": False, "backend": "windows_sapi_powershell", "reason": "sapi_failed"}
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                return {"ok": False, "backend": "windows_sapi_powershell", "reason": str(exc)}

    return {"ok": False, "backend": "unavailable", "reason": "no_os_native_tts_on_platform"}


def build_subtitles_srt(
    shots: list[dict],
    shot_records: list[dict],
    out_srt: Path,
    measured_durs: list[float] | None = None,
    work_dir: Path | None = None,
) -> Path | None:
    """Write an honest SRT subtitle file aligned to each shot's ffprobe-measured rendered duration (F3.4)."""
    by_id = {str(r.get("shot_id")): r for r in shot_records}
    entries: list[str] = []
    cursor = 0.0
    cue_idx = 0
    for idx, shot in enumerate(shots):
        sid = str(shot.get("shot_id") or "")
        rec = by_id.get(sid)
        fallback_dur = float(rec.get("actual_duration_s") or shot.get("duration_s") or 4.0) if rec else float(shot.get("duration_s") or 4.0)
        if measured_durs is not None and idx < len(measured_durs):
            dur = float(measured_durs[idx])
        elif work_dir is not None:
            dur = _measured_clip_duration(work_dir, rec, fallback_dur)
        else:
            dur = fallback_dur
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
        try:
            clip_path = safe_rel_path(work_dir, str(rec["output_path"]))
        except ValueError:
            clip_path = None
        if clip_path is not None and clip_path.is_file():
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


def apply_clip_audio_policy(
    shots: list[dict],
    clip_paths: list[Path],
    work_dir: Path,
    tts_shot_ids: set[str] | None = None,
) -> list[Path]:
    """Strip native audio on shots configured with audio_source='tts' or 'mute' (or active TTS) to prevent double vocals (F3.3)."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        return list(clip_paths)
    out_paths: list[Path] = []
    for idx, (shot, cpath) in enumerate(zip(shots, clip_paths), 1):
        sid = str(shot.get("shot_id") or f"s{idx:02d}")
        audio_src = shot.get("audio_source")
        strip_native = (audio_src in ("tts", "mute")) or (
            audio_src is None and tts_shot_ids is not None and sid in tts_shot_ids
        )
        if not strip_native or not cpath.is_file():
            out_paths.append(cpath)
            continue
        import assemble
        _v, a_stream, _fmt = assemble.probe(cpath)
        if a_stream is None:
            out_paths.append(cpath)
            continue
        muted_clip = work_dir / "_runtime_audio" / f"stripped_{idx:03d}_{cpath.name}"
        muted_clip.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(
            [
                ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-protocol_whitelist", "file,pipe", "-i", str(cpath),
                "-map", "0:v:0", "-an", "-c:v", "copy", str(muted_clip),
            ],
            capture_output=True,
            timeout=30.0,
        )
        if r.returncode != 0 or not muted_clip.is_file() or muted_clip.stat().st_size == 0:
            detail = r.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"FFMPEG_FAILED: could not strip native audio for {sid}. {detail}")
        out_paths.append(muted_clip)
    return out_paths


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
    native_audio_shots = 0
    muted_shots = 0
    tts_shot_ids: list[str] = []
    cursor = 0.0

    for idx, (shot, dur) in enumerate(zip(shots, measured_durs), 1):
        sid = str(shot.get("shot_id") or f"s{idx:02d}")
        audio_src = shot.get("audio_source")
        text = _shot_spoken_text(shot)
        if audio_src == "native":
            native_audio_shots += 1
        elif audio_src == "mute":
            muted_shots += 1
        elif text and total_len > 0.1:
            wav_path = shot_file(work_dir / "_runtime_audio", f"{idx:03d}_{sid}", "_vo.wav")
            res = synth(text, wav_path, voice=shot.get("voice"))
            if res.get("ok") and wav_path.is_file():
                safe_start = round(min(cursor, max(0.0, total_len - 0.1)), 3)
                tracks.append({"path": wav_path, "start_s": safe_start, "gain": 1.0})
                tts_generated += 1
                tts_shot_ids.append(sid)
            else:
                tts_skipped += 1
        cursor += dur

    has_dialogue = tts_generated > 0 or any(
        s.get("audio_source") == "native" and bool(_shot_spoken_text(s)) for s in shots
    )
    bgm_included = False
    if bgm_path and Path(bgm_path).is_file():
        tracks.append({
            "path": Path(bgm_path),
            "start_s": 0.0,
            "gain": 0.22 if has_dialogue else 0.65,
        })
        bgm_included = True

    srt_path = build_subtitles_srt(
        shots, shot_records, work_dir / "film_master.srt", measured_durs=measured_durs, work_dir=work_dir
    )
    summary = {
        "tts_generated": tts_generated,
        "tts_skipped": tts_skipped,
        "native_audio_shots": native_audio_shots,
        "muted_shots": muted_shots,
        "tts_shot_ids": tts_shot_ids,
        "measured_durations_s": [round(d, 4) for d in measured_durs],
        "bgm_included": bgm_included,
        "subtitles_generated": bool(srt_path),
        "track_count": len(tracks),
    }
    return tracks, srt_path, summary
