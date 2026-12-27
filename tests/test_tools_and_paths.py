"""Local programs are started by full path, and every file stays in its own folder.

Ordinary names keep working: Chinese, other Unicode, spaces and punctuation.
"""
import argparse
import ast
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import test_orchestrator_and_content_gate as shared
from test_v1_core_defects import CoreDefectCase, full_shot

ROOT = shared.ROOT
SCRIPTS = ROOT / "scripts"

from adapters import blender_adapter, hyperframes_adapter
from adapters.base import ShotRequest
from core import audio_pipeline, motion_gate, orchestrator, paths, shot_binding, tools
import validate_shotlist

GOOD_NAMES = ["s01", "第一場 雨夜", "scène-é 02", "R&D 100%", "a;b,c=(1)!", "ひかり_03", "x.y", "s01 ", "s01."]
BAD_NAMES = ["", "  ", ".", "..", "../up", "a/b", "a\\b", "C:x", "a:b", "a\0b", "a\nb", "\ud800", "what?", "CON", None, 7, ["s01"]]
ECHO = "import json, os, sys\njson.dump(sys.argv[1:], open(os.environ['ECHO_FILE'], 'w', encoding='utf-8'))\n"


class TempCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def program(self, folder: Path, name: str) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (name + ".exe" if sys.platform == "win32" else name)
        path.write_bytes(b"#!/bin/sh\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def work_in(self, folder: Path):
        before = os.getcwd()
        folder.mkdir(parents=True, exist_ok=True)
        os.chdir(folder)
        self.addCleanup(os.chdir, before)

    def files(self) -> set[str]:
        return {p.relative_to(self.base).as_posix() for p in self.base.rglob("*") if p.is_file()}


class ProgramLookupTests(TempCase):
    def test_only_full_folders_on_path_are_searched(self):
        project = self.base / "project"
        self.program(project, "ffmpeg")
        self.program(project / "bin", "ffmpeg")
        installed = self.program(self.base / "程式 tools", "ffmpeg")
        self.work_in(project)
        vague = ["", ".", "bin", os.path.join(".", "bin")]
        if sys.platform == "win32":
            drive, rest = os.path.splitdrive(str(project))
            vague += [rest, drive + ".", drive]
        with mock.patch.dict(os.environ, PATH=os.pathsep.join(vague)):
            self.assertIsNone(tools.find_tool("ffmpeg"))
            with self.assertRaises(FileNotFoundError):
                tools.require_tool("ffmpeg")
        with mock.patch.dict(os.environ, PATH=os.pathsep.join([*vague, str(installed.parent)])):
            self.assertEqual(Path(tools.find_tool("ffmpeg")), installed)
            self.assertEqual(Path(tools.require_tool("ffmpeg")), installed)

    def test_folders_and_plain_files_are_not_programs(self):
        (self.base / ("blender.exe" if sys.platform == "win32" else "blender")).mkdir()
        (self.base / "ffmpeg").write_text("not executable", encoding="utf-8")
        with mock.patch.dict(os.environ, PATH=str(self.base)):
            self.assertIsNone(tools.find_tool("blender"))
            self.assertIsNone(tools.find_tool("ffmpeg"))

    @unittest.skipUnless(sys.platform == "win32", "Windows launchers")
    def test_windows_launchers_only_where_asked(self):
        launcher = self.base / "hyperframes.cmd"
        launcher.write_text("@exit /b 0\r\n", encoding="ascii")
        with mock.patch.dict(os.environ, PATH=f'"{self.base}"'):
            self.assertIsNone(tools.find_tool("hyperframes"))
            self.assertEqual(Path(tools.find_tool("hyperframes", launchers=True)), launcher)
            program = self.program(self.base, "hyperframes")
            self.assertEqual(Path(tools.find_tool("hyperframes", launchers=True)), program)

    def test_system_programs_come_from_the_system_folder(self):
        self.program(self.base, "say")
        self.program(self.base, "powershell")
        self.work_in(self.base)
        with mock.patch.dict(os.environ, PATH=str(self.base), SystemRoot=str(self.base), windir=str(self.base)):
            if sys.platform == "win32":
                for name in ("powershell", "cmd"):
                    found = Path(tools.system_tool(name))
                    self.assertTrue(found.is_file())
                    self.assertFalse(found.is_relative_to(self.base))
            elif sys.platform == "darwin":
                self.assertEqual(tools.system_tool("say"), "/usr/bin/say")
                self.assertEqual(tools.system_tool("afconvert"), "/usr/bin/afconvert")
            else:
                self.assertIsNone(tools.system_tool("say"))

    def test_scripts_use_the_shared_lookup(self):
        """No script starts a program by bare name, through a shell, or through another lookup."""
        for path in sorted(SCRIPTS.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                where = f"{path.relative_to(ROOT).as_posix()}:{getattr(node, 'lineno', 0)}"
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    self.assertNotIn((node.value.id, node.attr), {
                        ("shutil", "which"), ("os", "system"), ("os", "popen"), ("os", "startfile")}, where)
                if isinstance(node, ast.ImportFrom) and node.module in ("shutil", "subprocess"):
                    self.fail(f"{where}: import the module, so that this check can see the calls")
                if isinstance(node, ast.Call):
                    self.assertNotIn("shell", [k.arg for k in node.keywords], where)
                    if (isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                            and node.func.value.id == "subprocess" and node.args):
                        self.assertNotIsInstance(node.args[0], (ast.Constant, ast.JoinedStr), where)
                if isinstance(node, ast.List) and len(node.elts) > 1:
                    first, second = (e.value if isinstance(e, ast.Constant) else None for e in node.elts[:2])
                    if isinstance(first, str) and isinstance(second, str) and second.startswith("-"):
                        self.assertTrue(first.startswith("-"), f"{where}: {first} is started by bare name")


class LauncherTests(TempCase):
    ARGS = ["render", "片 段/第一場 雨夜.html", "--output", "a;b,c=(1) it's ~@#$.mp4"]

    def test_every_part_is_quoted_or_the_call_is_refused(self):
        with mock.patch.object(tools, "system_tool", return_value="C:\\System\\cmd.exe"):
            line = tools.launcher_command("C:\\工具 x\\hyperframes.cmd", self.ARGS)
            self.assertEqual(line, '"C:\\System\\cmd.exe" /d /v:off /s /c "'
                             + " ".join(f'"{p}"' for p in ["C:\\工具 x\\hyperframes.cmd", *self.ARGS]) + '"')
            for char in '"%!^&|<>\n\r\t\0':
                for call in ((f"C:\\a{char}b\\x.cmd", ["ok"]), ("C:\\x.cmd", [f"a{char}b"])):
                    with self.assertRaisesRegex(ValueError, "LAUNCHER_PATH_UNSUPPORTED"):
                        tools.launcher_command(*call)
            with self.assertRaises(ValueError):
                tools.launcher_command("C:\\x.cmd", ["folder\\"])
        with mock.patch.object(tools, "system_tool", return_value=None), self.assertRaises(RuntimeError):
            tools.launcher_command("C:\\x.cmd", ["ok"])

    @unittest.skipUnless(sys.platform == "win32", "runs a real Windows launcher")
    def test_a_real_launcher_receives_its_arguments_unchanged(self):
        folder = self.base / "工具 tools (x)"
        folder.mkdir()
        (folder / "echo.py").write_text(ECHO, encoding="utf-8")
        launcher = folder / "hyperframes.cmd"
        launcher.write_text(f'@echo off\r\n"{sys.executable}" "%~dp0echo.py" %*\r\n', encoding="ascii")
        out = self.base / "argv.json"
        r = subprocess.run(hyperframes_adapter.command_for(str(launcher), self.ARGS), capture_output=True,
                           env={**tools.tool_environment(), "ECHO_FILE": str(out)}, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), self.ARGS)

    def npm_install(self, local: bool) -> tuple[Path, Path]:
        """The files npm leaves for a global install, or for one inside a project."""
        root = self.base / "R&D 100% 工具"
        modules = root / "node_modules"
        script = modules / "hyperframes" / "bin" / "hyperframes.mjs"
        script.parent.mkdir(parents=True)
        script.write_text(ECHO, encoding="utf-8")
        (modules / "hyperframes" / "package.json").write_text(
            json.dumps({"bin": {"hyperframes": "bin/hyperframes.mjs"}}), encoding="utf-8")
        folder = modules / ".bin" if local else root
        folder.mkdir(exist_ok=True)
        launcher = folder / "hyperframes.cmd"
        launcher.write_text("@exit /b 9\r\n", encoding="ascii")
        return launcher, script

    def test_an_npm_install_runs_without_its_launcher(self):
        for local in (False, True):
            with self.subTest(local=local):
                launcher, script = self.npm_install(local)
                node = launcher.parent / "node.exe"
                node.write_bytes(b"")
                with mock.patch.object(hyperframes_adapter.sys, "platform", "win32"):
                    command = hyperframes_adapter.command_for(str(launcher), self.ARGS)
                self.assertEqual(command, [str(node), str(script), *self.ARGS])
                shared.shutil.rmtree(self.base / "R&D 100% 工具")

    @unittest.skipUnless(sys.platform == "win32", "runs real Windows programs")
    def test_an_npm_install_in_an_unusual_folder_receives_its_arguments_unchanged(self):
        launcher, script = self.npm_install(local=False)
        stand_in = self.base / "node.py"
        stand_in.write_text(ECHO, encoding="utf-8")
        os.replace(shared._windows_program(stand_in), launcher.parent / "node.exe")
        out = self.base / "argv.json"
        args = [*self.ARGS, "R&D 100%.mp4"]
        r = subprocess.run(hyperframes_adapter.command_for(str(launcher), args), capture_output=True,
                           env={**tools.tool_environment(), "ECHO_FILE": str(out)}, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), [str(script), *args])

    def test_a_package_entry_outside_its_package_is_not_used(self):
        launcher, _ = self.npm_install(local=False)
        (launcher.parent / "node.exe").write_bytes(b"")
        manifest = launcher.parent / "node_modules" / "hyperframes" / "package.json"
        for text in ('{"bin": "../../x.mjs"}', '{"bin": {}}', '{"bin": 3}', "[]", "{", ""):
            manifest.write_text(text, encoding="utf-8")
            self.assertIsNone(hyperframes_adapter._node_command(launcher), text)

    def test_adapters_report_programs_they_cannot_start_safely(self):
        (self.base / "a.html").write_text("<p>", encoding="utf-8")
        (self.base / "a.py").write_text("", encoding="utf-8")
        request = ShotRequest(shot_id="s01", prompt="x", duration_s=2.0, aspect_ratio="16:9", output_path=Path("o.mp4"))
        cases = [
            (blender_adapter.BlenderAdapter(self.base, script_path="a.py", blender_exe=exe), "BLENDER_EXE_REQUIRED")
            for exe in ("/x/blender.cmd", "blender.exe", "/x/blender")
        ] + [
            (hyperframes_adapter.HyperFramesAdapter(self.base, composition_path="a.html", hyperframes_exe=exe),
             "HYPERFRAMES_LAUNCHER_UNSUPPORTED") for exe in ("/x/hyperframes.ps1", "hyperframes.cmd")
        ]
        with mock.patch.object(hyperframes_adapter.sys, "platform", "win32"), \
             mock.patch.object(subprocess, "run") as run:
            for adapter, code in cases:
                if sys.platform == "win32":
                    for field in ("blender_exe", "hyperframes_exe"):
                        value = getattr(adapter, field, "")
                        if value.startswith("/"):
                            setattr(adapter, field, "C:" + value)
                self.assertEqual(adapter.generate(request).error_code, code)
            run.assert_not_called()


class FileNameTests(TempCase):
    def test_ordinary_names_are_kept_and_others_refused(self):
        for name in GOOD_NAMES:
            self.assertTrue(paths.is_file_stem(name), name)
            self.assertEqual(paths.shot_file(self.base, name, ".mp4"), self.base / f"{name}.mp4")
        for name in BAD_NAMES:
            self.assertFalse(paths.is_file_stem(name), name)
            with self.assertRaises(ValueError):
                paths.shot_file(self.base, name, ".mp4")

    def test_planning_warns_and_rendering_refuses(self):
        plan = {"shots": [full_shot()]}
        for name, bad in (("第一場 R&D 100%", False), ("../up", True)):
            plan["shots"][0]["shot_id"] = name
            codes = [w["code"] for w in validate_shotlist.validate(plan)[1]]
            self.assertEqual("BAD_SHOT_ID" in codes, bad)
        with mock.patch.object(orchestrator.probe_env, "probe_environment") as probe, \
             self.assertRaisesRegex(ValueError, "BAD_SHOT_ID"):
            orchestrator.execute_production(plan=plan, base_dir=self.base, out_dir=self.base / "film")
        probe.assert_not_called()
        self.assertEqual(self.files(), set())

    def test_per_shot_records_stay_in_their_folder(self):
        clip = self.base / "clip.mp4"
        clip.write_bytes(b"clip")
        (self.base / "up.mp4").write_bytes(b"keep")
        (self.base / "up.meta.json").write_text("{}", encoding="utf-8")
        folder = self.base / "film" / "_records"
        before = self.files()
        five = dict.fromkeys(("composite_sha256", "motion_gate_version", "shot_sha256"), "x")
        for name in ("../up", "../../up", "a/b", "C:x", "a\0b"):
            self.assertIsNone(orchestrator._load_approved_entry(name, folder))
            for save in (
                lambda: orchestrator._save_approved_clip(name, clip, {}, five, folder),
                lambda: orchestrator._quarantine_rejected_clip(name, clip, 1, {}, folder),
                lambda: orchestrator._save_gate_dispute(name, clip, {}, [], None, folder),
                lambda: audio_pipeline.prepare_audio_tracks(
                    [{"shot_id": name, "duration_s": 2.0, "dialogue": "hi"}], [], folder,
                    tts_fn=lambda *a, **k: self.fail("a voice file was requested")),
            ):
                with self.assertRaises(ValueError):
                    save()
        self.assertEqual(self.files(), before)

    def test_recorded_clip_and_reference_names_stay_inside_the_work_folder(self):
        work = self.base / "work"
        work.mkdir()
        (self.base / "up.mp4").write_bytes(b"x")
        with mock.patch("assemble.probe", side_effect=AssertionError("an outside file was opened")):
            self.assertEqual(audio_pipeline._measured_clip_duration(work, {"output_path": "../up.mp4"}, 3.5), 3.5)
        project = self.base / "project"
        project.mkdir()
        (project / "a.png").write_bytes(b"png")
        self.assertIsNone(shot_binding._stage("a.png", work, project, "../../up"))
        self.assertEqual(shot_binding._stage("a.png", work, project, "001_第一場 雨夜").name, "001_第一場 雨夜_a.png")
        self.assertEqual(self.files(), {"up.mp4", "project/a.png", "work/_runtime_refs/001_第一場 雨夜_a.png"})


class MediaCallTests(TempCase):
    def commands(self, module, action) -> list[list[str]]:
        done = subprocess.CompletedProcess([], 1, stdout=b"", stderr=b"")
        with mock.patch.object(module.subprocess, "run", return_value=done) as run:
            action()
        return [[str(part) for part in call.args[0]] for call in run.call_args_list]

    def test_file_reads_allow_only_local_protocols(self):
        clip = self.base / "a.mp4"
        clip.write_bytes(b"x")
        records = [{"provenance": {"backend": "blender_headless_cli"}, "output_path": "a.mp4"}] * 2
        actions = [
            lambda: orchestrator._extract_last_frame(clip, self.base / "1.png"),
            lambda: orchestrator._extract_frame_at(clip, 0.0, self.base / "2.png"),
            lambda: orchestrator._identical_blender_clips(records, self.base),
            lambda: motion_gate._probe_video_stream(clip),
        ]
        for action in actions:
            for command in self.commands(orchestrator, action):
                self.assertTrue(Path(command[0]).is_absolute(), command)
                self.assertEqual(command[command.index("-protocol_whitelist") + 1], "file,pipe")

    def test_macos_voice_files_are_full_paths(self):
        self.work_in(self.base)
        for name in ("-v.wav", "a:b.wav", "語音 1.wav"):
            if sys.platform == "win32" and ":" in name:
                continue
            for convert in ("/usr/bin/afconvert", None):
                seen = []

                def run(command, **_):
                    seen.append([str(part) for part in command])
                    if "-o" in seen[-1]:
                        Path(seen[-1][seen[-1].index("-o") + 1]).write_bytes(b"x")
                    return subprocess.CompletedProcess(command, 0, b"", b"")

                with self.subTest(name=name, convert=convert), \
                     mock.patch.object(audio_pipeline.sys, "platform", "darwin"), \
                     mock.patch.object(audio_pipeline, "system_tool",
                                       side_effect={"say": "/usr/bin/say", "afconvert": convert}.get), \
                     mock.patch.object(audio_pipeline, "find_tool", return_value="/opt/ffmpeg"), \
                     mock.patch.object(audio_pipeline.subprocess, "run", side_effect=run):
                    audio_pipeline.synthesize_dialogue_wav("hello", Path(name))
                    self.assertEqual(len(seen), 2)
                    for part in (seen[0][seen[0].index("-o") + 1], seen[1][-1]):
                        self.assertTrue(Path(part).is_absolute(), part)
                    if convert is None:
                        at = seen[1].index("-i")
                        self.assertEqual(seen[1][at - 2:at], ["-protocol_whitelist", "file,pipe"])

    def test_text_no_program_can_receive_is_reported(self):
        cases = [("a\0b", "o.wav", None), ("hello", "o.wav", "v\0x"), ("hello", "o\0.wav", None),
                 ("hello", "o.wav", 5), ("hello", "\ud800.wav", None) if os.name == "posix" else ("\0", "o.wav", None)]
        for platform in (sys.platform, "win32", "darwin"):
            for text, name, voice in cases:
                with mock.patch.object(audio_pipeline.sys, "platform", platform), \
                     mock.patch.object(audio_pipeline, "system_tool", return_value="/x"), \
                     mock.patch.object(audio_pipeline.subprocess, "run") as run:
                    result = audio_pipeline.synthesize_dialogue_wav(text, self.base / name, voice=voice)
                self.assertEqual((result["ok"], result["reason"]), (False, "invalid_characters"))
                run.assert_not_called()

    def test_a_broken_character_on_a_real_system_voice_does_not_raise(self):
        result = audio_pipeline.synthesize_dialogue_wav("hello \ud800", self.base / "o.wav", timeout_s=60)
        self.assertIn(result["ok"], (True, False))

    def test_blender_prompt_is_always_a_value(self):
        parser = argparse.ArgumentParser()
        for option in ("--output", "--duration", "--aspect", "--prompt"):
            parser.add_argument(option)
        (self.base / "a.py").write_text("", encoding="utf-8")
        exe = "C:\\b\\blender.exe" if sys.platform == "win32" else "/b/blender"
        for prompt in ("slow push in", "-dark alley", "--output=elsewhere.mp4", "--help", "-1", "雨夜 \"quoted\"", ""):
            adapter = blender_adapter.BlenderAdapter(self.base, script_path="a.py", blender_exe=exe)
            request = ShotRequest(shot_id="s01", prompt=prompt, duration_s=2.0, aspect_ratio="16:9", output_path=Path("o.mp4"))
            command = self.commands(blender_adapter, lambda: adapter.generate(request))[0]
            parsed = parser.parse_args(command[command.index("--") + 1:])
            self.assertEqual(parsed.prompt, prompt)
            self.assertEqual(Path(parsed.output), self.base / "o.mp4")


class OrdinaryNamesEndToEndTests(CoreDefectCase):
    def test_unusual_but_legal_names_still_render(self):
        for name, engine in (("第一場 R&D 100%", "blender"), ("第二場 雨夜 (b)", "hyperframes"),
                             ("s03 ", "blender"), ("s04.", "blender"),
                             ("s05 ", "hyperframes"), ("s06.", "hyperframes")):
            with self.subTest(engine=engine, name=name):
                cli, calls = self.engine(engine, ["real"])
                before = len(calls())
                shot = full_shot(shot_id=name)
                page = self.work / "頁 面.html"
                page.write_text("<p>scene</p>", encoding="utf-8")
                if engine == "hyperframes":
                    shot.update(production_intent="graphic", html_entry=page.name)
                rel = Path("clips") / f"001_{name}.mp4"
                out = orchestrator.render_shot_with_fallback(
                    shot=shot, out_rel=rel, base_dir=self.work, probe_report=self.probe(**{engine: cli}),
                    comfy_url="http://127.0.0.1:9", workflows_dir=shared.ROOT / "assets/workflows",
                    comfy_poll_s=0.02, comfy_timeout_s=5.0, project_dir=self.work,
                    approved_dir=self.work / "_approved_clips",
                    **({"blender_script": self.scene_script()} if engine == "blender" else {}))
                self.assertTrue(out["ok"], out)
                self.assertEqual(len(calls()), before + 1)
                self.assertEqual((self.work / rel).read_bytes(), self.real_bytes)


if __name__ == "__main__":
    unittest.main()
