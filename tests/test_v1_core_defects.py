"""Core-defect regression suite: what the shotlist declares must reach the engine.

Every engine here is a stand-in: an HTTP server that answers like ComfyUI, and a script that
answers like the Blender or HyperFrames command line. The suite proves what is sent, counted,
refused and recorded. It proves nothing about picture quality on a real GPU or in real Blender.
"""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

import test_orchestrator_and_content_gate as shared

ROOT = shared.ROOT
WORKFLOWS = ROOT / "assets/workflows"

from adapters.base import ShotRequest
import director
from core import budget_planner, hardware_profiles, motion_gate, orchestrator, shot_binding

FAKE_ENGINE = '''#!/usr/bin/env python3
"""Stand-in for a render CLI: logs the call, then copies a prepared clip to --output.

Like the real HyperFrames it takes a folder and prints bytes that not every code page can decode.
"""
import json, os, shutil, sys
sys.stdout.buffer.write(b"\\xe2\\x96\\x88 \\x81\\xff\\n")
log, clips, mode = {log!r}, {clips!r}, {mode!r}
calls = json.load(open(log, encoding="utf-8")) if os.path.exists(log) else []
ctx = os.environ.get("ONYX_SHOT_CONTEXT")
entry = {{"argv": sys.argv[1:], "context": json.load(open(ctx, encoding="utf-8")) if ctx else None}}
if sys.argv[1] == "render":
    name = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--composition=")), "index.html")
    entry["html"] = open(os.path.join(sys.argv[2], name), encoding="utf-8").read()
calls.append(entry)
json.dump(calls, open(log, "w", encoding="utf-8"))
if mode == "crash":
    sys.exit(3)
shutil.copyfile(clips[(len(calls) - 1) % len(clips)], sys.argv[sys.argv.index("--output") + 1])
'''


def full_shot(**changes) -> dict:
    """A shot that uses the formal schema fields and no free-form prompt."""
    shot = {
        "shot_id": "s01", "duration_s": 2.0, "space": "hotel_corridor", "shot_type": "medium_closeup",
        "camera_move": "slow_push_in", "action": "Lin opens the envelope",
        "screen_direction": "right_to_left",
        "visible_objects": ["brass_key"], "space_forbidden_objects": ["elevator"],
        "identity_blocks": {"lin": "woman in her 30s, grey wool coat, short black hair"},
        "timed_beats": [
            {"start_s": 0, "end_s": 1, "action": "her thumb breaks the wax seal", "camera": "locked_off"},
            {"start_s": 1, "end_s": 2, "action": "she looks up at the door"},
        ],
        "dialogue": "They know.", "sound_design": {"effects": "paper tearing", "music": "none"},
    }
    shot.update(changes)
    return shot


class CoreDefectCase(unittest.TestCase):
    _start_mock_comfy = shared.V1EndToEndOrchestratorTests._start_mock_comfy

    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.vids = shared._build_fixture_videos(Path(cls._td.name).resolve())
        cls.real_bytes = cls.vids["real"].read_bytes()
        cls.static_bytes = cls.vids["static"].read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.work = Path(td.name).resolve()

    def engine(self, name: str, clips: list[str], mode: str = "ok"):
        """Return (cli path, reader of recorded calls)."""
        log = self.work / f"{name}.calls.json"
        script = self.work / f"{name}.py"
        script.write_text(FAKE_ENGINE.format(
            log=str(log), clips=[str(self.vids[c]) for c in clips], mode=mode), encoding="utf-8")
        cli = script
        if sys.platform == "win32" and name == "blender":
            cli = shared._windows_program(script)
        elif sys.platform == "win32":
            cli = self.work / f"{name}.cmd"
            cli.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\nexit /b %errorlevel%\r\n', encoding="utf-8")
        else:
            script.chmod(script.stat().st_mode | stat.S_IXUSR)
        return cli, lambda: json.loads(log.read_text(encoding="utf-8")) if log.exists() else []

    def probe(self, comfy=False, blender=None, hyperframes=None, model="wan2.2_ti2v_5B_Q4_K_M.gguf") -> dict:
        return {
            "comfyui": {"reachable": comfy, "live_video_models": [model]},
            "blender": {"installed": blender is not None, "path": str(blender) if blender else None},
            "native_media": {"hyperframes_cli": {
                "installed": hyperframes is not None, "path": str(hyperframes) if hyperframes else None}},
            "hardware_profile": hardware_profiles.select_hardware_profile(
                gpus=[{"vendor": "nvidia", "name": "RTX 3070", "vram_mib": 8192}], max_vram_mib=8192,
                physical_ram_mib=40960, comfy={"reachable": comfy}, blender={"installed": blender is not None},
                system="Linux"),
            "film_ready": comfy or blender is not None,
        }

    def scene_script(self) -> Path:
        path = self.work / "my_scene.py"
        path.write_text("# the film's own Blender scene\n", encoding="utf-8")
        return path

    def render(self, shot: dict, probe: dict, url="http://127.0.0.1:9", **kw) -> dict:
        return orchestrator.render_shot_with_fallback(
            shot=shot, out_rel=Path("clips/001_s01.mp4"), base_dir=self.work, probe_report=probe,
            comfy_url=url, workflows_dir=WORKFLOWS, comfy_poll_s=0.02, comfy_timeout_s=5.0, **kw)

    def produce(self, plan: dict, probe: dict, url="http://127.0.0.1:9", **kw) -> dict:
        with mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=probe):
            return orchestrator.execute_production(
                plan=plan, base_dir=self.work, out_dir=self.work / "film", comfy_url=url,
                comfy_poll_s=0.02, comfy_timeout_s=5.0, **kw)

    def image(self, name: str) -> str:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((self.vids["real"].parent / "plate.png").read_bytes())
        return name

    @staticmethod
    def positive(submit: dict) -> str:
        """Prompt text of a submitted graph, for either bundled Wan workflow."""
        return next(n["inputs"]["text"] for k, n in sorted(submit.items())
                    if n["class_type"] == "CLIPTextEncode" and "watermark" not in n["inputs"]["text"])

    @staticmethod
    def negative(submit: dict) -> str:
        return next(n["inputs"]["text"] for n in submit.values()
                    if n["class_type"] == "CLIPTextEncode" and "watermark" in n["inputs"]["text"])


class DirectorParameterTransferTests(CoreDefectCase):
    """Scope 1 and 2: formal fields, camera, identity, beats and references."""

    def test_every_formal_field_reaches_the_submitted_prompt(self):
        url, state = self._start_mock_comfy()
        out = self.render(full_shot(), self.probe(comfy=True), url)
        self.assertTrue(out["ok"], out)
        text = self.positive(state["submits"][0])
        for piece in ("medium closeup", "slow push in", "Lin opens the envelope", "grey wool coat, short black hair",
                      "0-1s: her thumb breaks the wax seal", "0-1s camera: locked off", "1-2s: she looks up at the door",
                      "hotel corridor", "brass key", "right to left", "They know.", "paper tearing", "no music"):
            self.assertIn(piece, text)
        self.assertEqual(out["shot"]["director_binding"]["prompt"], text)

    def test_forbidden_objects_go_to_the_negative_prompt_only(self):
        url, state = self._start_mock_comfy()
        self.render(full_shot(), self.probe(comfy=True), url)
        self.assertNotIn("elevator", self.positive(state["submits"][0]))
        negative = self.negative(state["submits"][0])
        self.assertIn("elevator", negative)
        self.assertIn("slideshow", negative, "the workflow's own anti-slideshow terms must survive")

    def test_authored_prompt_is_kept_verbatim_and_not_repeated(self):
        plan = json.loads((ROOT / "assets/templates/shotlist.example.json").read_text(encoding="utf-8"))
        for shot in plan["shots"]:
            text, _ = shot_binding.compose_prompt(shot)
            self.assertTrue(text.startswith(shot["prompt"].strip()))
            for block in shot.get("identity_blocks", {}).values():
                self.assertEqual(text.count(block), 1, shot["shot_id"])
            for beat in shot["timed_beats"]:
                self.assertIn(shot_binding._norm(beat["action"]), shot_binding._norm(text))

    def test_legacy_fields_still_work(self):
        text, _ = shot_binding.compose_prompt({
            "shot_id": "x", "action": "a car turns", "visual_prompt": "wet asphalt",
            "camera_motion": "crane up", "lighting": "sodium lamps"})
        for piece in ("a car turns", "wet asphalt", "crane up", "sodium lamps"):
            self.assertIn(piece, text)

    def test_registry_first_frame_named_by_asset_ref_is_uploaded(self):
        url, state = self._start_mock_comfy()
        registry = [{"asset_id": "s01_first", "kind": "image", "role": "first_frame", "status": "approved",
                     "path": self.image("refs/first.png")}]
        out = self.render(full_shot(asset_refs=["s01_first"]), self.probe(comfy=True), url,
                          project_dir=self.work, asset_registry=registry)
        self.assertTrue(out["ok"], out)
        self.assertEqual(state["uploads"], 1)
        self.assertEqual(state["submits"][0]["4"]["inputs"]["image"], "uploaded_1.png")
        refs = out["shot"]["director_binding"]["references"]
        self.assertTrue(refs["complete"])
        self.assertEqual(refs["sent"][0]["asset_id"], "s01_first")

    def test_prompt_tag_binds_like_asset_refs(self):
        registry = [{"asset_id": "frame_a", "kind": "image", "role": "keyframe", "vendor_tag": "@Image1",
                     "path": self.image("refs/a.png")}]
        for prompt in ("Lin [frame_a] walks", "Lin @Image1 walks"):
            refs = shot_binding.resolve_references({"prompt": prompt}, registry, self.work, None, "t")
            self.assertEqual(refs["declared"], ["frame_a"])
            self.assertEqual(refs["start_frame"].as_posix(), "refs/a.png")

    def test_character_sheet_is_reported_unbound_not_used_as_a_frame(self):
        url, state = self._start_mock_comfy()
        plan = {"shots": [full_shot(asset_refs=["lin_sheet"])], "asset_registry": [
            {"asset_id": "lin_sheet", "kind": "image", "role": "character_sheet", "path": self.image("refs/sheet.png")}]}
        res = self.produce(plan, self.probe(comfy=True), url)
        self.assertTrue(res["ok"], res)
        self.assertNotIn("uploads", state)
        self.assertIn("s01", res["user_notice"])
        manifest = json.loads((self.work / res["files"]["delivery_manifest.json"]).read_text(encoding="utf-8"))
        refs = manifest["shots"][0]["director_binding"]["references"]
        self.assertFalse(refs["complete"])
        self.assertEqual(refs["unbound"][0]["reason"], "ENGINE_HAS_NO_REFERENCE_INPUT")

    def test_no_start_image_never_runs_an_image_workflow(self):
        # The image node's default name could match a stale file on a real server.
        url, state = self._start_mock_comfy(mode="spoof_static")
        out = self.render(full_shot(), self.probe(comfy=True), url)
        self.assertFalse(out["ok"])
        self.assertTrue(state["submits"])
        for submit in state["submits"]:
            self.assertNotIn("LoadImage", [n["class_type"] for n in submit.values()])

    def test_start_image_is_never_dropped_by_falling_back_to_text(self):
        url, state = self._start_mock_comfy(mode="spoof_static")
        out = self.render(full_shot(start_frame=self.image("refs/a.png")), self.probe(comfy=True), url,
                          project_dir=self.work)
        self.assertFalse(out["ok"])
        self.assertTrue(state["submits"])
        for submit in state["submits"]:
            self.assertIn("LoadImage", [n["class_type"] for n in submit.values()])

    def test_beats_lost_to_a_short_clip_are_reported(self):
        beats = shot_binding.beats_beyond(full_shot(), 1.0)
        self.assertEqual([b["start_s"] for b in beats], [1])
        self.assertEqual(shot_binding.beats_beyond(full_shot(), 2.0), [])


class BlenderFallbackTests(CoreDefectCase):
    """Scope 3: the script gets the shot, and demo pictures never become a film."""

    def test_custom_script_receives_the_whole_shot(self):
        cli, calls = self.engine("blender", ["real"])
        registry = [{"asset_id": "lin_sheet", "kind": "image", "role": "character_sheet", "path": self.image("refs/s.png")}]
        shot = full_shot(asset_refs=["lin_sheet"])
        out = self.render(shot, self.probe(blender=cli), blender_script=self.scene_script(),
                          project_dir=self.work, asset_registry=registry)
        self.assertTrue(out["ok"], out)
        call = calls()[0]
        for key in ("camera_move", "shot_type", "timed_beats", "identity_blocks", "screen_direction",
                    "space_forbidden_objects", "dialogue"):
            self.assertEqual(call["context"][key], shot[key])
        self.assertEqual(call["context"]["production_intent"], "performance")
        self.assertTrue(Path(call["context"]["reference_files"]["lin_sheet"]).name.endswith(".png"))
        self.assertIn("slow push in", call["argv"][call["argv"].index("--prompt") + 1])
        self.assertTrue(out["shot"]["director_binding"]["references"]["complete"])
        self.assertNotIn("previz_only", out["shot"]["provenance"])

    def test_bundled_template_cannot_be_delivered_as_film(self):
        cli, calls = self.engine("blender", ["real"])
        plan = {"shots": [full_shot()]}
        renamed = self.work / "totally_my_scene.py"
        renamed.write_bytes((WORKFLOWS / "blender_shot_template.py").read_bytes().replace(b"\n", b"\r\n"))
        for script in (None, renamed):
            res = self.produce(plan, self.probe(blender=cli), blender_script=script)
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "PREVIZ_TEMPLATE_NOT_FILM")
            self.assertIn("--blender-script", res["user_notice"])
        self.assertEqual(calls(), [], "a demo that cannot be delivered should not be rendered")
        self.assertFalse((self.work / "film").exists())

    def template_copies(self):
        """The bundled template as other editors, checkouts and tools may save it: the same program."""
        lf = (WORKFLOWS / "blender_shot_template.py").read_bytes().replace(b"\r", b"")
        return {
            "lf": lf,
            "crlf": lf.replace(b"\n", b"\r\n"),
            "crlf_twice": lf.replace(b"\n", b"\r\r\n"),
            "bom": b"\xef\xbb\xbf" + lf,
            "comment": b"# my own film\r\n" + lf.replace(b"\n", b"\r\n"),
            "layout": lf.replace(b"\n\n", b"\n\n\n") + b"\n\n",
            "docstring": b'"""My scene."""\n' + lf.split(b'"""', 2)[2],
        }

    def test_resaved_copies_of_the_template_are_still_the_demo(self):
        cli, calls = self.engine("blender", ["real"])
        for name, data in self.template_copies().items():
            with self.subTest(copy=name):
                script = self.work / f"scene_{name}.py"
                script.write_bytes(data)
                res = self.produce({"shots": [full_shot()]}, self.probe(blender=cli), blender_script=script)
                self.assertFalse(res["ok"])
                self.assertEqual(res["status"], "PREVIZ_TEMPLATE_NOT_FILM")
        self.assertEqual(calls(), [])

    def test_scene_adapted_from_the_template_is_delivered(self):
        cli, calls = self.engine("blender", ["real"])
        lf = self.template_copies()["lf"]
        adapted = lf.replace(b"primitive_plane_add(size=40", b"primitive_plane_add(size=60")
        self.assertNotEqual(adapted, lf)
        for name, data in (("lf", adapted), ("crlf", adapted.replace(b"\n", b"\r\n"))):
            with self.subTest(copy=name):
                script = self.work / f"adapted_{name}.py"
                script.write_bytes(data)
                res = self.produce({"shots": [full_shot()]}, self.probe(blender=cli), blender_script=script)
                self.assertEqual(res["status"], "FILM_DELIVERED", res)
                shutil.rmtree(self.work / "film")
        self.assertEqual(len(calls()), 2)

    def test_unreadable_python_is_not_taken_for_the_demo(self):
        for name, data in (("syntax", b"def broken(:\n"), ("nul", b"a = 1\0\n"), ("empty", b"")):
            with self.subTest(copy=name):
                script = self.work / f"{name}.py"
                script.write_bytes(data)
                self.assertFalse(shot_binding.is_same_script(script, WORKFLOWS / "blender_shot_template.py"))

    def test_motion_gate_rejects_a_demo_clip_even_when_it_moves(self):
        manifest = {"shots": [{
            "shot_id": "s01", "motion_class": "M2_3D_RENDER", "output_path": self.vids["real"].name,
            "provenance": {"backend": "blender_headless_cli", "previz_only": True}}]}
        base = self.vids["real"].parent
        film = motion_gate.verify_delivery(manifest, base_dir=base)
        self.assertFalse(film["passed"])
        self.assertEqual(film["status"], "PREVIZ_TEMPLATE_NOT_FILM")
        self.assertTrue(motion_gate.verify_delivery(manifest, delivery_mode="preview", base_dir=base)["passed"])

    def test_demo_html_page_cannot_be_delivered_as_film(self):
        cli, calls = self.engine("hyperframes", ["real"])
        plan = {"shots": [full_shot(production_intent="graphic", dialogue="")]}
        res = self.produce(plan, self.probe(hyperframes=cli))
        self.assertEqual(res["status"], "PREVIZ_TEMPLATE_NOT_FILM", res)
        self.assertEqual(calls(), [])

    def test_script_that_ignores_the_shot_is_caught(self):
        cli, _ = self.engine("blender", ["real"])
        plan = {"shots": [full_shot(), full_shot(shot_id="s02", action="the door opens")]}
        res = self.produce(plan, self.probe(blender=cli), blender_script=self.scene_script())
        self.assertEqual(res["status"], "BLENDER_SCRIPT_IGNORES_SHOT", res)
        self.assertEqual(res["identical_shots"], ["s01", "s02"])

    def test_script_that_varies_by_shot_is_delivered(self):
        cli, _ = self.engine("blender", ["real", "walk"])
        plan = {"shots": [full_shot(), full_shot(shot_id="s02", action="the door opens")]}
        res = self.produce(plan, self.probe(blender=cli), blender_script=self.scene_script())
        self.assertEqual(res["status"], "FILM_DELIVERED", res)

    def test_two_pages_with_one_name_stay_apart_and_carry_their_shot(self):
        cli, calls = self.engine("hyperframes", ["real", "walk"])
        for folder in ("a", "b"):
            (self.work / folder).mkdir()
            (self.work / folder / "card.html").write_text(f"<html><head></head><body>{folder}</body></html>", encoding="utf-8")
        shots = [full_shot(production_intent="graphic", html_entry="a/card.html", action="</script><b>x"),
                 full_shot(shot_id="s02", production_intent="graphic", html_entry="b/card.html")]
        res = self.produce({"shots": shots}, self.probe(hyperframes=cli))
        self.assertTrue(res["ok"], res)
        pages = [c["html"] for c in calls()]
        self.assertIn("<body>a</body>", pages[0])
        self.assertIn("<body>b</body>", pages[1])
        payload = json.loads(re.search(r"__ONYX_SHOT__ = (.*?);</script>", pages[0]).group(1))
        self.assertEqual(payload["action"], "</script><b>x")
        self.assertEqual(payload["camera_move"], "slow_push_in")

    def test_template_reads_the_shot_without_blender(self):
        with mock.patch.dict(sys.modules, {"bpy": mock.MagicMock()}):
            scope = {"__name__": "template"}
            exec(compile((WORKFLOWS / "blender_shot_template.py").read_text(encoding="utf-8"), "template", "exec"), scope)
        context = self.work / "shot.json"
        context.write_text(json.dumps(full_shot()), encoding="utf-8")
        args = mock.Mock(prompt="", shotlist=None, shot_id="s01")
        with mock.patch.dict(os.environ, {"ONYX_SHOT_CONTEXT": str(context)}):
            ctx = scope["_load_shot_context"](args)
        self.assertEqual(ctx["lens_mm"], 65.0)
        self.assertEqual(ctx["travel"], -1.0)
        start, end = ctx["camera_path"]
        self.assertLess(start[1], end[1], "push in must move toward the subject")


class GenerationCapTests(CoreDefectCase):
    """Scope 4: one counter per shot, whichever engines run."""

    def test_cap_spans_comfyui_and_blender(self):
        url, state = self._start_mock_comfy(mode="spoof_static")
        cli, calls = self.engine("blender", ["static"])
        out = self.render(full_shot(), self.probe(comfy=True, blender=cli), url, blender_script=self.scene_script())
        self.assertFalse(out["ok"])
        self.assertLessEqual(len(state["submits"]) + len(calls()), 3)
        self.assertEqual(out["generations_used"], len(state["submits"]) + len(calls()))

    def test_endless_oom_stops_at_the_cap(self):
        url, state = self._start_mock_comfy()
        cli, calls = self.engine("blender", ["real"], mode="crash")
        with mock.patch.object(orchestrator.ComfyUIAdapter, "_render", side_effect=RuntimeError("COMFYUI_OOM")) as sent:
            out = self.render(full_shot(), self.probe(comfy=True, blender=cli), url, blender_script=self.scene_script())
        self.assertEqual(sent.call_count, 2, "one generation is held back for the script")
        self.assertEqual(len(calls()), 1)
        self.assertEqual(out["code"], "GENERATION_CAP_REACHED")
        self.assertEqual(out["generations_used"], 3)

    def test_project_setting_lowers_the_cap(self):
        self.assertEqual([shot_binding.generation_cap(p) for p in (
            None, {}, {"max_retries_per_shot": 0}, {"max_retries_per_shot": 1}, {"max_retries_per_shot": 3},
            {"max_retries_per_shot": 99}, {"max_retries_per_shot": True})], [3, 3, 1, 2, 3, 3, 3])
        url, state = self._start_mock_comfy(mode="spoof_static")
        cli, calls = self.engine("blender", ["real"])
        res = self.produce({"project": {"max_retries_per_shot": 0}, "shots": [full_shot()]},
                           self.probe(comfy=True, blender=cli), url, blender_script=self.scene_script())
        self.assertFalse(res["ok"])
        self.assertEqual((len(state["submits"]), len(calls())), (1, 0))

    def test_refusal_before_dispatch_costs_nothing(self):
        cli, calls = self.engine("blender", ["real"])
        out = self.render(full_shot(aspect_ratio="4:3"), self.probe(blender=cli), blender_script=self.scene_script())
        self.assertFalse(out["ok"])
        self.assertEqual(out["generations_used"], 0)
        self.assertEqual(calls(), [])


class ProductionIntentTests(CoreDefectCase):
    """Scope 5: planner, renderer and gate read one intent."""

    def test_enum_matches_the_schema(self):
        schema = json.loads((ROOT / "schemas/shotlist.schema.json").read_text(encoding="utf-8"))
        spec = schema["properties"]["shots"]["items"]["properties"]["production_intent"]
        self.assertEqual(tuple(spec["enum"]), shot_binding.INTENTS)

    def test_planner_renderer_and_gate_agree(self):
        cases = [(full_shot(), "performance"), (full_shot(dialogue=""), "motion"),
                 (full_shot(dialogue="", shot_type="establishing"), "detail"),
                 (full_shot(production_intent="motion"), "motion")]
        url, _ = self._start_mock_comfy()
        for shot, wanted in cases:
            rows = director.route({"shots": [shot]}, set(), 0, 0, [], {"local_preview": False, "cpus": 1, "physical_mib": 1, "tools": {}})
            self.assertIn(wanted, json.dumps(rows, default=str))
            seen = []
            real = motion_gate.analyze_video_content
            with mock.patch.object(motion_gate, "analyze_video_content",
                                   side_effect=lambda p, shot_intent: seen.append(shot_intent) or real(p, shot_intent=shot_intent)):
                out = self.render(shot, self.probe(comfy=True), url)
            self.assertTrue(out["ok"], out)
            self.assertEqual((out["shot"]["production_intent"], seen), (wanted, [wanted]))
            (self.work / "clips/001_s01.mp4").unlink()

    def test_unknown_intent_is_refused_everywhere(self):
        bad = full_shot(production_intent="establishing")
        with self.assertRaisesRegex(ValueError, "INVALID_PRODUCTION_INTENT"):
            shot_binding.resolve_intent(bad)
        manifest = {"shots": [{
            "shot_id": "s01", "motion_class": "M3_NEURAL_VIDEO", "production_intent": "establishing",
            "allow_low_motion": True, "low_motion_reason": "x", "output_path": self.vids["static"].name,
            "provenance": {"backend": "comfyui_http_loopback"}}]}
        report = motion_gate.verify_delivery(manifest, base_dir=self.vids["static"].parent)
        self.assertFalse(report["passed"])
        self.assertEqual(report["errors"][0]["code"], "INVALID_PRODUCTION_INTENT")


class FaultInjectionTests(CoreDefectCase):
    """Broken inputs and engines stop the shot. They never turn into a different picture."""

    def test_missing_or_escaping_start_frame_stops_before_any_generation(self):
        outside = self.work.parent / "outside_onyx.png"
        for frame in ("refs/missing.png", "../" + outside.name, str(outside)):
            url, state = self._start_mock_comfy()
            res = self.produce({"shots": [full_shot(shot_id="ok"), full_shot(start_frame=frame)]},
                               self.probe(comfy=True), url)
            self.assertFalse(res["ok"])
            self.assertEqual([f["code"] for f in res["failures"]], ["START_FRAME_NOT_FOUND"])
            self.assertEqual(state["submits"], [])

    def test_unavailable_chain_source_stops_before_any_generation(self):
        for shots in ([full_shot(chain_from="previous")],
                      [full_shot(), full_shot(shot_id="s02", chain_from="nowhere")],
                      [full_shot(chain_from="s02"), full_shot(shot_id="s02")]):
            url, state = self._start_mock_comfy()
            res = self.produce({"shots": shots}, self.probe(comfy=True), url)
            self.assertEqual([f["code"] for f in res["failures"]], ["CHAIN_SOURCE_UNAVAILABLE"])
            self.assertEqual(state["submits"], [])

    def test_failed_chain_source_is_not_bridged_by_an_older_shot(self):
        url, state = self._start_mock_comfy()
        plan = {"shots": [full_shot(), full_shot(shot_id="s02", aspect_ratio="4:3"),
                          full_shot(shot_id="s03", chain_from="previous")]}
        res = self.produce(plan, self.probe(comfy=True), url)
        self.assertFalse(res["ok"])
        self.assertEqual(res["failures"][-1]["code"], "CHAIN_SOURCE_UNAVAILABLE")
        self.assertEqual(len(state["submits"]), 1)

    def test_missing_html_entry_does_not_fall_through_to_another_engine(self):
        url, state = self._start_mock_comfy()
        cli, calls = self.engine("hyperframes", ["real"])
        out = self.render(full_shot(production_intent="graphic", html_entry="cards/none.html"),
                          self.probe(comfy=True, hyperframes=cli), url, project_dir=self.work)
        self.assertEqual(out["code"], "HTML_ENTRY_NOT_FOUND")
        res = self.produce({"shots": [full_shot(shot_id="ok"), full_shot(
            production_intent="graphic", html_entry="../cards/none.html")]}, self.probe(comfy=True, hyperframes=cli), url)
        self.assertEqual([f["code"] for f in res["failures"]], ["HTML_ENTRY_NOT_FOUND"])
        self.assertEqual((state["submits"], calls()), ([], []))

    def test_low_motion_exemption_needs_a_declared_detail_shot(self):
        # Inferring "detail" from the shot type must not open the exemption by itself.
        base = {"shot_type": "insert", "dialogue": "", "allow_low_motion": True, "low_motion_reason": "clock face"}
        cli, _ = self.engine("blender", ["static"])
        for intent, passes in ((None, False), ("motion", False), ("detail", True)):
            shot = full_shot(**base, production_intent=intent)
            record = {"shot_id": "s01", "motion_class": "M2_3D_RENDER", "output_path": self.vids["static"].name,
                      "provenance": {"backend": "blender_headless_cli"}, **{k: v for k, v in shot.items() if k in base},
                      "production_intent": intent}
            issues, _analysis = motion_gate.verify_shot_motion(record, base_dir=self.vids["static"].parent)
            self.assertEqual(not issues, passes, intent)
            out = self.render(shot, self.probe(blender=cli), blender_script=self.scene_script())
            self.assertEqual(out["ok"], passes, intent)

    def test_crashing_blender_is_a_failure_not_a_delivery(self):
        cli, calls = self.engine("blender", ["real"], mode="crash")
        res = self.produce({"shots": [full_shot()]}, self.probe(blender=cli), blender_script=self.scene_script())
        self.assertEqual(res["status"], "PRODUCTION_FAILED")
        self.assertEqual(len(calls()), 1)
        self.assertFalse((self.work / "film").exists())

    def test_static_blender_output_is_still_rejected(self):
        cli, _ = self.engine("blender", ["static"])
        res = self.produce({"shots": [full_shot()]}, self.probe(blender=cli), blender_script=self.scene_script())
        self.assertFalse(res["ok"])
        self.assertEqual(res["failures"][0]["attempts"][-1]["status"], "motion_gate_rejected")

    def test_short_script_render_is_measured_not_assumed(self):
        cli, _ = self.engine("blender", ["real"])
        out = self.render(full_shot(duration_s=6.0), self.probe(blender=cli), blender_script=self.scene_script())
        self.assertTrue(out["ok"], out)
        self.assertAlmostEqual(out["shot"]["actual_duration_s"], 2.5, places=1)
        self.assertTrue(out["shot"]["degraded"])

    def test_superseded_and_missing_assets_are_named(self):
        registry = [
            {"asset_id": "old", "kind": "image", "role": "first_frame", "status": "superseded", "path": self.image("o.png")},
            {"asset_id": "gone", "kind": "image", "role": "prop", "path": "gone.png"},
            {"asset_id": "escape", "kind": "image", "role": "first_frame", "path": "../../etc/passwd"}]
        refs = shot_binding.resolve_references(
            {"asset_refs": ["old", "gone", "escape", "typo"]}, registry, self.work, self.work, "t")
        self.assertIsNone(refs["start_frame"])
        self.assertEqual({u["asset_id"]: u["reason"] for u in refs["unbound"]},
                         {"old": "SUPERSEDED", "gone": "FILE_NOT_FOUND", "escape": "FILE_NOT_FOUND", "typo": "NOT_IN_REGISTRY"})


class DependentCodeTests(CoreDefectCase):
    """Scope 7: callers the fixes touch."""

    def test_splitting_a_shot_keeps_beats_intent_and_chain(self):
        plan = {"shots": [
            full_shot(duration_s=6.0, timed_beats=[
                {"start_s": 0, "end_s": 2, "action": "a"}, {"start_s": 2, "end_s": 6, "action": "b"}]),
            full_shot(shot_id="s02", chain_from="s01")]}
        profile = self.probe(comfy=True)["hardware_profile"]
        shots = budget_planner.rebalance_shotlist_for_hardware(plan, profile)["shots"]
        parts = [s for s in shots if s["shot_id"].startswith("s01_p")]
        self.assertGreater(len(parts), 1)
        for part in parts:
            self.assertEqual(part["production_intent"], "performance")
            for beat in part["timed_beats"]:
                self.assertTrue(0 <= beat["start_s"] < beat["end_s"] <= part["duration_s"] + 0.01, beat)
        self.assertEqual(shots[-1]["chain_from"], parts[-1]["shot_id"])

    def test_request_context_is_frozen_like_other_fields(self):
        req = ShotRequest("s", "p", 1.0, "16:9", Path("o.mp4"), shot_context={"beats": [1]})
        with self.assertRaises(TypeError):
            req.shot_context["beats"] = []


if __name__ == "__main__":
    unittest.main()
