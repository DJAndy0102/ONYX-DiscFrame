# Windows & macOS Native Media Invocation Guide (Zero-Cost Local Tools)

Use this guide to leverage **free, built-in OS media capabilities** and **local hardware-accelerated FFmpeg encoders** before asking the user to install paid tools or cloud APIs. Run `python scripts/probe_env.py` first and inspect `native_media` to see what is already available on the machine.

---

## 1. Free Offline Voice / Dialogue TTS (Zero API Cost)

Use OS-native TTS for scratch dialogue, timing lock, narration, or offline production when no paid TTS API is authorized.

### macOS (`say` + `afconvert`, built-in)
```bash
# List installed voices (e.g. Meijia for zh-TW, Tingting for zh-CN, Samantha for en-US)
say -v '?'

# Synthesize directly to 48kHz stereo WAV/M4A ready for assemble.py
say -v Meijia -r 185 -o dialogue_s01.aiff "台北的雨夜，霓虹燈在積水上倒映。"
afconvert -f WAVE -d LEI16@48000 dialogue_s01.aiff dialogue_s01.wav
```

### Windows (PowerShell + .NET `System.Speech`, built-in)
```powershell
powershell -NoProfile -Command "
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8;
Add-Type -AssemblyName System.Speech;
\$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;
\$s.Rate = 0;
\$s.SetOutputToWaveFile('dialogue_s01.wav');
\$s.Speak('台北的雨夜，霓虹燈在積水上倒映。');
\$s.Dispose();
"
```
- To list available Windows voices: `$s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }`.
- Normalize to 48kHz stereo if needed: `ffmpeg -y -i dialogue_s01.wav -ar 48000 -ac 2 dialogue_s01_48k.wav`.

---

## 2. Free Hardware-Accelerated FFmpeg Encoding

Check `probe_env.py` → `native_media.ffmpeg_hw_encoders` (or run `ffmpeg -hide_banner -encoders | findstr /i "amf nvenc qsv videotoolbox"`). Always fall back cleanly to `libx264` if a hardware encoder fails on an unusual pixel format or driver.

| Platform / GPU | Free FFmpeg Encoder | Recommended Example Flags |
| :--- | :--- | :--- |
| **AMD GPU (Windows/Linux, e.g. RX 9060 XT)** | `h264_amf` | `-c:v h264_amf -quality balanced -rc cqp -qp_i 20 -qp_p 22 -pix_fmt yuv420p` |
| **NVIDIA GPU (Windows/Linux, e.g. RTX 3070)** | `h264_nvenc` | `-c:v h264_nvenc -preset p5 -cq 20 -pix_fmt yuv420p` |
| **Intel iGPU / QuickSync (e.g. Core Ultra 7 265K)** | `h264_qsv` | `-c:v h264_qsv -global_quality 20 -pix_fmt nv12` |
| **macOS Apple Silicon / Intel** | `h264_videotoolbox` | `-c:v h264_videotoolbox -q:v 65 -pix_fmt yuv420p` |
| **Universal Software Fallback** | `libx264` | `-c:v libx264 -crf 18 -preset medium -pix_fmt yuv420p` |

---

## 3. Native Inspection & Capture (Zero Extra Installs)

- **macOS media inspection**: `afinfo audio.wav`, `mdls clip.mp4`, `ffprobe -v error -show_streams -show_format -of json clip.mp4`.
- **macOS native screen/window capture** (for tutorials or WebGL playback recording if needed): `ffmpeg -f avfoundation -list_devices true -i ""`.
- **Windows media inspection**: `ffprobe -v error -show_streams -show_format -of json clip.mp4`.
- **Windows audio mixing / stem assembly**: always prefer `scripts/assemble.py` (uses FFmpeg `amix` + `alimiter` + atomic staging).

---

## 4. Windows Agent Sandbox Pitfalls & Fixes

1. **`ffmpeg.exe` crashes with `0x000000000000005C` (Memory could not be read)** inside restricted desktop sandboxes (e.g. Codex Desktop sandbox with `Gyan.FFmpeg` MSYS2 builds):
   - **Diagnosis**: Test `ffmpeg -version` in a normal PowerShell window. If it exits `0` outside the sandbox, the binary is healthy and only the sandbox is blocking MSYS2/DLL memory access.
   - **Fix**: Request elevated / non-sandboxed execution for FFmpeg commands, or use a static non-MSYS2 FFmpeg build. Do **not** fake outputs or skip `motion_gate.py`.
2. **PowerShell UTF-8 garbling on Chinese/Japanese text**: Always set `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8` or pass UTF-8 JSON files instead of inline shell strings.

---

## 5. Minimal Free Provisioning (If FFmpeg Is Missing)

Never silently install software; ask the user and offer the minimal free command:
- **Windows**: `winget install Gyan.FFmpeg`
- **macOS**: `brew install ffmpeg`
- **Linux (Debian/Ubuntu)**: `sudo apt-get install -y ffmpeg`

## Verified Hardware Encoders & PowerShell Compatibility

- `ffmpeg -encoders` listing `h264_nvenc` / `h264_amf` / `h264_qsv` / `h264_videotoolbox` does **not** prove the encoder works on the current GPU/driver. `scripts/probe_env.py` runs a 1-frame `64x64` null-output smoke test and separates `listed_hw_encoders` from `verified_hw_encoders`; always fall back to `libx264` if no encoder is verified.
- On Windows, `System.Speech.Synthesis.SpeechSynthesizer` is built into Windows PowerShell 5.1 (`powershell.exe`); PowerShell 7 (`pwsh.exe`) may require calling `powershell.exe` explicitly for SAPI TTS.
