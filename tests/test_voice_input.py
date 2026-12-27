"""System voices receive dialogue unchanged, whatever punctuation it contains."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from core import audio_pipeline  # noqa: E402

LINES = ["it's", "\u2018a\u2019; x", "\u201ca\u201d", "$(x) `x` ;", "-f name", "一\n二", "\u201aa\u201b"]


class VoiceInputTests(unittest.TestCase):
    def call(self, platform, text):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(audio_pipeline.sys, "platform", platform), \
             mock.patch.object(audio_pipeline.shutil, "which", return_value="tool"), \
             mock.patch.object(audio_pipeline.subprocess, "run") as run:
            run.return_value.returncode = 1
            audio_pipeline.synthesize_dialogue_wav(text, Path(tmp) / "o\u2019ut.wav", voice="V\u2019x")
        return run.call_args_list[0]

    def test_windows_voice(self):
        commands = set()
        for text in LINES:
            call = self.call("win32", text)
            commands.add(tuple(call.args[0]))
            self.assertEqual(call.kwargs["env"]["ONYX_TTS_TEXT"], " ".join(text.split()))
            self.assertEqual(call.kwargs["env"]["ONYX_TTS_VOICE"], "V\u2019x")
        self.assertEqual(len(commands), 1)

    def test_macos_voice(self):
        for text in LINES:
            call = self.call("darwin", text)
            self.assertEqual(call.args[0][-2:], ["-f", "-"])
            self.assertEqual(call.kwargs["input"].decode("utf-8"), " ".join(text.split()))

    def test_installed_system_voice_speaks_every_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = audio_pipeline.synthesize_dialogue_wav("hello", Path(tmp) / "hello.wav", timeout_s=60)
            if not first["ok"]:
                self.skipTest(f"no working system voice here: {first['backend']} {first['reason']}")
            for n, text in enumerate(LINES):
                out = Path(tmp) / f"o\u2019ut {n}.wav"
                result = audio_pipeline.synthesize_dialogue_wav("hello " + text, out, timeout_s=60)
                self.assertTrue(result["ok"], (text, result))
                self.assertEqual(out.read_bytes()[:4], b"RIFF")


if __name__ == "__main__":
    unittest.main()
