"""V1 Regression Suite: Real Pixel Content Gate, Hardware-Adaptive Profiles, and End-to-End director --render."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import probe_env
from core import hardware_profiles, motion_gate, orchestrator


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def _windows_program(script: Path) -> Path:
    """A real .exe beside script that runs it, made from the launcher pip gives console scripts."""
    from pip._vendor import distlib
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        archive.writestr("__main__.py", f"import runpy\nrunpy.run_path({str(script)!r}, run_name='__main__')\n")
    program = script.with_suffix(".exe")
    launcher = (Path(distlib.__file__).parent / "t64.exe").read_bytes()
    program.write_bytes(launcher + f'#!"{sys.executable}"\r\n'.encode("utf-8") + body.getvalue())
    return program


def _write_mock_cli(directory: Path, stem: str, target_mp4: Path) -> Path:
    """Create a cross-platform executable mock CLI that copies target_mp4 to --output.

    On Windows Blender is a program and an npm-installed HyperFrames is a .cmd launcher.
    """
    py_script = directory / f"{stem}.py"
    py_script.write_text(
        "#!/usr/bin/env python3\n"
        "import os, shutil, sys\n"
        "page = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--composition=')), 'index.html')\n"
        "if sys.argv[1] == 'render' and not os.path.isfile(os.path.join(sys.argv[2], page)):\n"
        "    sys.exit('Not a directory with a composition')\n"
        "out = sys.argv[sys.argv.index('--output') + 1]\n"
        f"shutil.copyfile({str(target_mp4)!r}, out)\n",
        encoding="utf-8",
    )
    if sys.platform == "win32" and "blender" in stem:
        return _windows_program(py_script)
    if sys.platform == "win32":
        cmd_wrapper = directory / f"{stem}.cmd"
        cmd_wrapper.write_text(
            f'@echo off\r\n"{sys.executable}" "{py_script}" %*\r\n',
            encoding="utf-8",
        )
        return cmd_wrapper
    py_script.chmod(py_script.stat().st_mode | stat.S_IXUSR)
    return py_script


def _build_fixture_videos(d: Path) -> dict[str, Path]:
    plate = d / "plate.png"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:duration=1", "-frames:v", "1", str(plate))

    f_static = d / "static.mp4"
    _ffmpeg("-loop", "1", "-i", str(plate), "-t", "2.5", "-r", "12", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f_static))

    f_kb = d / "kenburns.mp4"
    _ffmpeg(
        "-loop", "1", "-i", str(plate),
        "-vf", "zoompan=z='min(zoom+0.004,1.25)':x='iw/2-(iw/zoom/2)+on*0.9':y='ih/2-(ih/zoom/2)':d=60:s=320x180:fps=24",
        "-t", "2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f_kb),
    )

    f_pan = d / "pure_pan.mp4"
    _ffmpeg(
        "-loop", "1", "-i", str(plate),
        "-vf", "zoompan=z='1.15':x='on*1.2':y='ih/2-(ih/zoom/2)':d=60:s=320x180:fps=24",
        "-t", "2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f_pan),
    )

    f_rain = d / "static_rain.mp4"
    _ffmpeg(
        "-loop", "1", "-i", str(plate),
        "-vf", "noise=alls=22:allf=t+u",
        "-t", "2.5", "-r", "12", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f_rain),
    )

    f_real = d / "real_motion.mp4"
    _ffmpeg(
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=2.5",
        "-f", "lavfi", "-i", "color=c=red:s=60x85:rate=12:duration=2.5",
        "-f", "lavfi", "-i", "color=c=yellow:s=48x48:rate=12:duration=2.5",
        "-filter_complex", "[0:v][1:v]overlay=x='20+80*t':y='45+22*sin(4*t)'[tmp];[tmp][2:v]overlay=x='240-70*t':y='25+25*cos(3*t)'",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f_real),
    )

    f_walk = d / "person_walk.mp4"
    _ffmpeg(
        "-loop", "1", "-i", str(plate),
        "-f", "lavfi", "-i", "color=c=blue:s=50x95:rate=12:duration=2.5",
        "-filter_complex", "[0:v][1:v]overlay=x='30+80*t':y='55+10*sin(6*t)':shortest=1",
        "-t", "2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f_walk),
    )

    return {
        "static": f_static,
        "kenburns": f_kb,
        "pan": f_pan,
        "rain": f_rain,
        "real": f_real,
        "walk": f_walk,
    }


class V1ContentMotionGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.base = Path(cls._td.name).resolve()
        cls.vids = _build_fixture_videos(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def _spoofed_manifest(self, rel_path: str) -> dict:
        return {
            "shots": [{
                "shot_id": "s01",
                "motion_class": "M3_NEURAL_VIDEO",
                "output_path": rel_path,
                "provenance": {"backend": "comfyui_http_loopback"},
            }]
        }

    def test_spoofed_static_mp4_is_rejected(self):
        rep = motion_gate.verify_delivery(self._spoofed_manifest("static.mp4"), delivery_mode="film", base_dir=self.base)
        self.assertFalse(rep["passed"])
        self.assertEqual(rep["status"], "SLIDESHOW_REJECTED")
        self.assertEqual(rep["content_analysis"]["s01"]["verdict"], "REJECT_STATIC_SLIDESHOW")
        self.assertTrue(rep["user_notices"])

    def test_spoofed_ken_burns_zoompan_is_rejected(self):
        rep = motion_gate.verify_delivery(self._spoofed_manifest("kenburns.mp4"), delivery_mode="film", base_dir=self.base)
        self.assertFalse(rep["passed"])
        self.assertEqual(rep["status"], "SLIDESHOW_REJECTED")
        self.assertEqual(rep["content_analysis"]["s01"]["verdict"], "REJECT_KEN_BURNS_PAN_ZOOM")

    def test_spoofed_pure_pan_is_rejected(self):
        rep = motion_gate.verify_delivery(self._spoofed_manifest("pure_pan.mp4"), delivery_mode="film", base_dir=self.base)
        self.assertFalse(rep["passed"])
        self.assertEqual(rep["status"], "SLIDESHOW_REJECTED")
        self.assertEqual(rep["content_analysis"]["s01"]["verdict"], "REJECT_KEN_BURNS_PAN_ZOOM")

    def test_spoofed_static_plus_rain_particles_is_rejected(self):
        rep = motion_gate.verify_delivery(self._spoofed_manifest("static_rain.mp4"), delivery_mode="film", base_dir=self.base)
        self.assertFalse(rep["passed"])
        self.assertEqual(rep["status"], "SLIDESHOW_REJECTED")
        self.assertEqual(rep["content_analysis"]["s01"]["verdict"], "REJECT_PARTICLE_OVER_STATIC")

    def test_real_multi_object_and_walking_subject_pass(self):
        for name in ("real_motion.mp4", "person_walk.mp4"):
            rep = motion_gate.verify_delivery(self._spoofed_manifest(name), delivery_mode="film", base_dir=self.base)
            self.assertTrue(rep["passed"], f"{name} failed: {rep}")
            self.assertEqual(rep["status"], "PASS")
            self.assertEqual(rep["content_analysis"]["s01"]["verdict"], "PASS_REAL_MOTION")

    def test_fail_closed_missing_or_corrupt_video_informs_user(self):
        # Missing file
        rep_missing = motion_gate.verify_delivery(self._spoofed_manifest("does_not_exist.mp4"), delivery_mode="film", base_dir=self.base)
        self.assertFalse(rep_missing["passed"])
        self.assertEqual(rep_missing["status"], "CONTENT_VERIFICATION_FAILED")
        self.assertTrue(rep_missing["user_notices"])

        # Missing output_path (metadata-only spoof attempt)
        no_path = {"shots": [{"shot_id": "s01", "motion_class": "M3_NEURAL_VIDEO", "provenance": {"backend": "comfyui_http_loopback"}}]}
        rep_no_path = motion_gate.verify_delivery(no_path, delivery_mode="film", base_dir=self.base)
        self.assertFalse(rep_no_path["passed"])
        self.assertEqual(rep_no_path["status"], "CONTENT_VERIFICATION_FAILED")
        self.assertTrue(rep_no_path["user_notices"])

        # Corrupt MP4 bytes
        corrupt = self.base / "corrupt.mp4"
        corrupt.write_bytes(b"not a real video file")
        rep_corrupt = motion_gate.verify_delivery(self._spoofed_manifest("corrupt.mp4"), delivery_mode="film", base_dir=self.base)
        self.assertFalse(rep_corrupt["passed"])
        self.assertEqual(rep_corrupt["status"], "CONTENT_VERIFICATION_FAILED")
        self.assertTrue(rep_corrupt["user_notices"])


class V1HardwareProfileTests(unittest.TestCase):
    def test_amd_rx_9060_xt_16gb_profile(self):
        prof = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon RX 9060 XT", "vram_mib": 16384}],
            max_vram_mib=16384,
            physical_ram_mib=65536,
            comfy={"reachable": True},
            blender={"installed": True},
            system="Windows",
        )
        self.assertEqual(prof["tier"], "amd_rocm_16gb_plus")
        self.assertIn("--disable-pinned-memory", prof["comfy_launch_flags"])
        self.assertNotIn("--lowvram", prof["comfy_launch_flags"])
        self.assertEqual(prof["comfy_launch_flags"], ["--reserve-vram", "3", "--disable-pinned-memory", "--fp16-vae"])
        self.assertEqual(prof["backend_fallback_order"], ["comfyui_http_loopback", "blender_headless_cli"])
        ladder = hardware_profiles.build_retry_ladder(prof, "16:9")
        self.assertEqual((ladder[0]["width"], ladder[0]["height"]), (832, 480))
        self.assertEqual((ladder[1]["width"], ladder[1]["height"]), (832, 480))

    def test_nvidia_rtx_3070_8gb_profile(self):
        prof = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "nvidia", "name": "NVIDIA GeForce RTX 3070", "vram_mib": 8192}],
            max_vram_mib=8192,
            physical_ram_mib=40960,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        self.assertEqual(prof["tier"], "nvidia_cuda_8gb")
        self.assertEqual(prof["quantization_hint"], "q4_k_m_gguf")
        self.assertEqual(prof["offload_mode"], "ram_offload_recommended")
        ladder = hardware_profiles.build_retry_ladder(prof, "16:9")
        self.assertEqual((ladder[0]["width"], ladder[0]["height"]), (832, 480))

    def test_amd_mid_vram_and_unknown_vram_flags(self):
        prof_8g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon RX 7600", "vram_mib": 8192}],
            max_vram_mib=8192,
            physical_ram_mib=32768,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        self.assertEqual(prof_8g["tier"], "amd_rocm_8gb")
        self.assertEqual(prof_8g["comfy_launch_flags"], ["--lowvram", "--reserve-vram", "2", "--disable-pinned-memory", "--fp16-vae"])

        prof_unk = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon GPU", "vram_mib": None}],
            max_vram_mib=None,
            physical_ram_mib=32768,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        self.assertEqual(prof_unk["comfy_launch_flags"], ["--lowvram", "--disable-pinned-memory", "--fp16-vae"])

    def test_requires_gguf_matrix_across_all_tiers(self):
        cases = [
            ("nvidia", 8192, True),
            ("amd", 8192, True),
            ("amd", 16384, False),
            ("nvidia", 16384, False),
            (None, None, False),
        ]
        for vendor, vram, expected in cases:
            gpus = [{"vendor": vendor, "name": f"Mock {vendor}", "vram_mib": vram}] if vendor else []
            prof = hardware_profiles.select_hardware_profile(
                gpus=gpus,
                max_vram_mib=vram,
                physical_ram_mib=32768,
                comfy={"reachable": bool(vendor)},
                blender={"installed": True},
                system="Windows",
            )
            self.assertIs(prof["requires_gguf"], expected, f"vendor={vendor} vram={vram} tier={prof['tier']}")

    def test_cpu_only_skips_neural_video_and_prefers_blender(self):
        prof = hardware_profiles.select_hardware_profile(
            gpus=[],
            max_vram_mib=None,
            physical_ram_mib=16384,
            comfy={"reachable": False},
            blender={"installed": True},
            system="Windows",
        )
        self.assertEqual(prof["tier"], "low_vram_or_cpu_only")
        self.assertFalse(prof["neural_video_capable"])
        self.assertEqual(prof["backend_fallback_order"], ["blender_headless_cli"])


class V1EndToEndOrchestratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.media_dir = Path(cls._td.name).resolve()
        cls.vids = _build_fixture_videos(cls.media_dir)
        cls.real_bytes = cls.vids["real"].read_bytes()
        cls.static_bytes = cls.vids["static"].read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.work = Path(td.name).resolve()
        # Write a minimal valid 2-shot shotlist
        src_plan = json.loads((ROOT / "assets/templates/shotlist.example.json").read_text(encoding="utf-8"))
        src_plan["shots"] = src_plan["shots"][:2]
        # Keep valid beats/durations from template (first 2 shots)
        self.plan_path = self.work / "plan.json"
        self.plan_path.write_text(json.dumps(src_plan), encoding="utf-8")

    def _start_mock_comfy(self, mode: str = "normal"):
        real_bytes = self.real_bytes
        static_bytes = self.static_bytes
        state = {"submits": [], "counter": 0}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _json(self, obj, code=200):
                b = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/system_stats":
                    self._json({"devices": [{"name": "Mock GPU", "vram_total": 8 * 1024**3}]})
                elif self.path == "/object_info":
                    obj = {
                        "UNETLoader": {"input": {"required": {"unet_name": [["wan2.2_ti2v_5B_Q4_K_M.gguf"]]}}},
                        "CLIPLoader": {}, "VAELoader": {}, "LoadImage": {}, "CLIPTextEncode": {},
                        "Wan22ImageToVideoLatent": {}, "KSampler": {}, "VAEDecode": {}, "VAEDecodeTiled": {},
                        "CreateVideo": {}, "SaveVideo": {},
                    }
                    if mode != "no_gguf_node":
                        obj["UnetLoaderGGUF"] = {"input": {"required": {"unet_name": [["wan2.2_ti2v_5B_Q4_K_M.gguf"]]}}}
                    self._json(obj)
                elif self.path.startswith("/history/"):
                    pid = self.path.split("/history/", 1)[1]
                    if mode == "oom_then_ok" and pid == "p1":
                        self._json({pid: {"status": {"status_str": "error", "messages": [["execution_error", {"exception_message": "CUDA out of memory"}]]}}})
                    else:
                        self._json({pid: {"status": {"status_str": "success"}, "outputs": {"11": {"videos": [{"filename": f"{pid}.mp4", "subfolder": "", "type": "output"}]}}}})
                elif self.path.startswith("/view?"):
                    blob = static_bytes if mode == "spoof_static" else real_bytes
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Length", str(len(blob)))
                    self.end_headers()
                    self.wfile.write(blob)
                else:
                    self._json({}, 404)

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(n)
                if self.path == "/upload/image":
                    state["uploads"] = state.get("uploads", 0) + 1
                    self._json({"name": f"uploaded_{state['uploads']}.png"})
                    return
                data = json.loads(raw.decode("utf-8"))
                state["counter"] += 1
                pid = f"p{state['counter']}"
                state["submits"].append(data.get("prompt"))
                self._json({"prompt_id": pid})

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)  # Runs first: stop the loop, then close its socket.
        return f"http://127.0.0.1:{srv.server_address[1]}", state

    def test_director_render_end_to_end_and_oom_retry(self):
        url, state = self._start_mock_comfy(mode="oom_then_ok")
        r = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "director.py"),
                "--shotlist", "plan.json",
                "--render", "out_film",
                "--comfy-url", url,
                "--no-blender-fallback",
            ],
            cwd=self.work, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertTrue(out["production"]["ok"])
        self.assertEqual(out["production"]["status"], "FILM_DELIVERED")
        self.assertTrue((self.work / out["files"]["film_master.mp4"]).is_file())
        self.assertTrue((self.work / out["files"]["delivery_manifest.json"]).is_file())
        # First shot hit OOM on attempt 1 (width 832) and retried on attempt 2 (width 640), plus shot 2 -> 3 submits
        self.assertEqual(len(state["submits"]), 3)
        self.assertEqual(state["submits"][0]["1"]["inputs"]["unet_name"], "wan2.2_ti2v_5B_Q4_K_M.gguf")
        self.assertGreater(state["submits"][0]["7"]["inputs"]["width"], state["submits"][1]["7"]["inputs"]["width"])

    def test_spoofed_static_comfy_output_falls_back_to_blender_m2(self):
        url, _ = self._start_mock_comfy(mode="spoof_static")
        # Create a fake blender executable that writes a real dynamic MP4 to --output
        fake_blender = _write_mock_cli(self.work, "fake_blender", self.vids["real"])

        plan = json.loads(self.plan_path.read_text(encoding="utf-8"))
        plan["shots"] = plan["shots"][:1]
        probe_rep = {
            "comfyui": {"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_Q4_K_M.gguf"]},
            "blender": {"installed": True, "path": str(fake_blender)},
            "hardware_profile": hardware_profiles.select_hardware_profile(
                gpus=[{"vendor": "nvidia", "name": "RTX 3070", "vram_mib": 8192}],
                max_vram_mib=8192,
                physical_ram_mib=40960,
                comfy={"reachable": True},
                blender={"installed": True},
                system="Linux",
            ),
        }
        outcome = orchestrator.render_shot_with_fallback(
            shot=plan["shots"][0],
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe_rep,
            comfy_url=url,
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=True,
            comfy_poll_s=0.02,
            comfy_timeout_s=5.0,
        )
        self.assertTrue(outcome["ok"], outcome)
        self.assertEqual(outcome["shot"]["motion_class"], "M2_3D_RENDER")
        self.assertTrue(outcome["shot"]["fallback_used"])
        self.assertEqual(outcome["attempts"][0]["status"], "motion_gate_rejected")
        self.assertEqual(outcome["attempts"][-1]["backend"], "blender")

    def test_conservative_no_auto_start_comfyui_by_default(self):
        # Create a stopped fake ComfyUI directory; without --auto-start-comfyui, orchestrator must NOT spawn it
        fake_comfy = self.work / "ComfyUI"
        (fake_comfy / "models").mkdir(parents=True)
        (fake_comfy / "main.py").write_text("raise SystemExit('should not run')\n", encoding="utf-8")

        plan = json.loads(self.plan_path.read_text(encoding="utf-8"))
        res = orchestrator.execute_production(
            plan=plan,
            base_dir=self.work,
            out_dir=self.work / "out_blocked",
            comfy_url="http://127.0.0.1:18999",
            comfy_dir=str(fake_comfy),
            auto_start_comfyui=False,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "BLOCKED_NO_VIDEO_BACKEND")
        self.assertFalse(res["auto_start"]["attempted"])
        self.assertIn("--auto-start-comfyui", res["user_notice"])



    def test_oom_retry_reduces_frames_4n1_and_honest_duration_shortfall(self):
        url, state = self._start_mock_comfy(mode="oom_then_ok")

        # Configure 8GB NVIDIA profile (step 1 max_frames=49@16fps, step 2 max_frames=33@16fps)
        # with a 5.0s shot so step 1 submits 49 frames, OOMs, step 2 submits 33 frames (2.0625s < 5.0s).
        shot = {"shot_id": "s01", "duration_s": 5.0, "aspect_ratio": "16:9", "action": "Rainy street walk"}
        prof_8g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "nvidia", "name": "RTX 3070", "vram_mib": 8192}],
            max_vram_mib=8192,
            physical_ram_mib=32768,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        ladder = hardware_profiles.build_retry_ladder(prof_8g, "16:9")
        self.assertEqual([s["max_frames"] for s in ladder], [49, 33])

        probe = {
            "film_ready": True,
            "hardware_profile": prof_8g,
            "comfyui": {"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_Q4_K_M.gguf"]},
            "blender": {"installed": False},
        }
        res = orchestrator.render_shot_with_fallback(
            shot=shot,
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url=url,
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
            comfy_poll_s=0.02,
        )
        self.assertTrue(res["ok"], res)
        self.assertGreaterEqual(len(state["submits"]), 2)
        f1 = state["submits"][0]["7"]["inputs"]["length"]
        f2 = state["submits"][1]["7"]["inputs"]["length"]
        self.assertEqual(f1, 49)
        self.assertEqual(f2, 33)
        self.assertLess(f2, f1)
        self.assertEqual((f1 - 1) % 4, 0)
        self.assertEqual((f2 - 1) % 4, 0)

        shot_rec = res["shot"]
        self.assertEqual(shot_rec["actual_duration_s"], 33 / 16.0)
        self.assertTrue(shot_rec["degraded"])
        self.assertEqual(shot_rec["provenance"]["requested_duration_s"], 5.0)

        # Verify execute_production surfaces non-zero duration_shortfall_s
        orig_probe = orchestrator.probe_env.probe_environment
        orchestrator.probe_env.probe_environment = lambda **kw: probe
        try:
            plan = {"shots": [shot]}
            out_dir = self.work / "out_short"
            prod = orchestrator.execute_production(
                plan=plan,
                base_dir=self.work,
                out_dir=out_dir,
                comfy_url=url,
                allow_blender_fallback=False,
                comfy_poll_s=0.02,
            )
            self.assertTrue(prod["ok"], prod)
            self.assertGreater(prod["duration_shortfall_s"], 0.0)
            self.assertIn("user_notice", prod)
        finally:
            orchestrator.probe_env.probe_environment = orig_probe

    def test_amd_16gb_with_fp16_submits_prompt_and_not_blocked_by_gguf_preflight(self):
        url, state = self._start_mock_comfy(mode="normal")
        prof_16g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon RX 9060 XT", "vram_mib": 16384}],
            max_vram_mib=16384,
            physical_ram_mib=65536,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        self.assertEqual(prof_16g["tier"], "amd_rocm_16gb_plus")
        self.assertFalse(prof_16g["requires_gguf"])
        probe = {
            "film_ready": True,
            "hardware_profile": prof_16g,
            "comfyui": {"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_fp16.safetensors"]},
            "blender": {"installed": False},
        }
        shot = {"shot_id": "s01", "duration_s": 4.0, "aspect_ratio": "16:9", "action": "Rainy street dolly"}
        res = orchestrator.render_shot_with_fallback(
            shot=shot,
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url=url,
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
            comfy_poll_s=0.02,
        )
        self.assertTrue(res["ok"], res)
        self.assertGreaterEqual(len(state["submits"]), 1)

    def test_8gb_profile_with_fp16_returns_needs_gguf_model_without_submitting_prompt(self):
        url, state = self._start_mock_comfy(mode="normal")
        prof_8g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "nvidia", "name": "RTX 3070", "vram_mib": 8192}],
            max_vram_mib=8192,
            physical_ram_mib=32768,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        self.assertTrue(prof_8g["requires_gguf"])
        probe = {
            "film_ready": True,
            "hardware_profile": prof_8g,
            "comfyui": {"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_fp16.safetensors"]},
            "blender": {"installed": False},
        }
        shot = {"shot_id": "s01", "duration_s": 4.0, "aspect_ratio": "16:9", "action": "Night bus arrives"}
        res = orchestrator.render_shot_with_fallback(
            shot=shot,
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url=url,
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
            comfy_poll_s=0.02,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "NEEDS_GGUF_MODEL")
        self.assertEqual(len(state["submits"]), 0)
        detail = res["error_detail"]
        self.assertIn("UnetLoaderGGUF", detail["required_node"])
        self.assertIn("ComfyUI-GGUF", detail["required_node"])
        self.assertEqual(detail["model_directory"], "ComfyUI/models/unet")
        self.assertIn("QuantStack/Wan2.2-TI2V-5B-GGUF", detail["recommended_file"])

    def test_deps_check_reports_unet_loader_gguf_availability(self):
        from adapters.comfyui_adapter import ComfyUIAdapter
        url_ok, _ = self._start_mock_comfy(mode="normal")
        ad_ok = ComfyUIAdapter(
            base_dir=self.work,
            server_url=url_ok,
            workflow_path=ROOT / "assets/workflows/wan22_t2v_5b.workflow.json",
            schema_path=ROOT / "assets/workflows/wan22_t2v_5b.schema.json",
        )
        d_ok = ad_ok.deps_check(require_gguf=True)
        self.assertTrue(d_ok["ok"])
        self.assertTrue(d_ok["has_gguf_loader"])

        url_no, _ = self._start_mock_comfy(mode="no_gguf_node")
        ad_no = ComfyUIAdapter(
            base_dir=self.work,
            server_url=url_no,
            workflow_path=ROOT / "assets/workflows/wan22_t2v_5b.workflow.json",
            schema_path=ROOT / "assets/workflows/wan22_t2v_5b.schema.json",
        )
        d_no = ad_no.deps_check(require_gguf=True)
        self.assertFalse(d_no["ok"])
        self.assertFalse(d_no["has_gguf_loader"])
        self.assertIn("UnetLoaderGGUF", d_no["missing_nodes"])

    def test_chain_from_extracts_last_frame_and_switches_next_shot_to_i2v(self):
        url, state = self._start_mock_comfy(mode="normal")
        prof_16g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon RX 9060 XT", "vram_mib": 16384}],
            max_vram_mib=16384,
            physical_ram_mib=65536,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        probe = {
            "film_ready": True,
            "hardware_profile": prof_16g,
            "comfyui": {"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_fp16.safetensors"]},
            "blender": {"installed": False},
        }
        plan = {
            "shots": [
                {"shot_id": "s01", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Rainy bus stop wide"},
                {"shot_id": "s02", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Actor steps forward", "chain_from": "s01"},
            ]
        }
        orig_probe = orchestrator.probe_env.probe_environment
        orchestrator.probe_env.probe_environment = lambda **kw: probe
        try:
            res = orchestrator.execute_production(
                plan=plan,
                base_dir=self.work,
                out_dir=self.work / "out_chain",
                comfy_url=url,
                allow_blender_fallback=False,
                comfy_poll_s=0.02,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(state["submits"]), 2)
            # Shot 1 has no start frame -> T2V (no LoadImage node "4")
            self.assertNotIn("4", state["submits"][0])
            # Shot 2 chains from s01 -> extracts last frame -> uploads & uses I2V (node "4" LoadImage)
            self.assertIn("4", state["submits"][1])
            manifest_rel = res["files"]["delivery_manifest.json"]
            manifest = json.loads((self.work / manifest_rel).read_text(encoding="utf-8"))
            self.assertEqual(manifest["shots"][1]["provenance"].get("chained_from"), "s01")
        finally:
            orchestrator.probe_env.probe_environment = orig_probe

    def test_deep_audit_project_aspect_ratio_and_project_relative_start_frame(self):
        url, state = self._start_mock_comfy(mode="normal")
        # Place a user reference frame in project root (self.work), NOT inside staging work dir
        ref_dir = self.work / "refs"
        ref_dir.mkdir(exist_ok=True)
        (ref_dir / "hero.png").write_bytes(bytes([137, 80, 78, 71, 13, 10, 26, 10]) + b"fake")

        prof_16g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon RX 9060 XT", "vram_mib": 16384}],
            max_vram_mib=16384,
            physical_ram_mib=65536,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        probe = {
            "film_ready": True,
            "hardware_profile": prof_16g,
            "comfyui": {"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_fp16.safetensors"]},
            "blender": {"installed": False},
        }
        # Vertical 9:16 defined ONLY at project level, and relative start_frame in refs/hero.png
        plan = {
            "project": {"name": "vertical_test", "aspect_ratio": "9:16"},
            "shots": [
                {"shot_id": "s01", "duration_s": 2.0, "start_frame": "refs/hero.png", "action": "Rainy vertical walk"},
            ],
        }
        orig_probe = orchestrator.probe_env.probe_environment
        orchestrator.probe_env.probe_environment = lambda **kw: probe
        try:
            res = orchestrator.execute_production(
                plan=plan,
                base_dir=self.work,
                out_dir=self.work / "out_vert",
                comfy_url=url,
                allow_blender_fallback=False,
                comfy_poll_s=0.02,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(state["submits"]), 1)
            # Must inherit 9:16 (480x832) instead of defaulting to 16:9 (832x480)
            self.assertEqual(state["submits"][0]["7"]["inputs"]["width"], 480)
            self.assertEqual(state["submits"][0]["7"]["inputs"]["height"], 832)
            # Must stage & upload project-relative start_frame and pick I2V (node "4")
            self.assertIn("4", state["submits"][0])
            self.assertEqual(state.get("uploads"), 1)
        finally:
            orchestrator.probe_env.probe_environment = orig_probe

    def test_deep_audit_hyperframes_graphic_route_uses_composition_path_and_blocks_traversal(self):
        # Create a mock hyperframes CLI script that copies our real_motion mp4 to --output
        fake_hf = _write_mock_cli(self.work, "fake_hyperframes", self.vids["real"])

        probe = {
            "hardware_profile": {"neural_video_capable": False},
            "comfyui": {"reachable": False},
            "blender": {"installed": False},
            "native_media": {"hyperframes_cli": {"installed": True, "path": str(fake_hf)}},
        }
        # 1) Graphic shot with default template succeeds (verifies composition_path kwarg fix!)
        res_ok = orchestrator.render_shot_with_fallback(
            shot={"shot_id": "g01", "duration_s": 2.5, "production_intent": "graphic", "action": "Title card"},
            out_rel=Path("clips/g01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url="http://127.0.0.1:8188",
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
        )
        self.assertTrue(res_ok["ok"], res_ok)
        self.assertEqual(res_ok["shot"]["adapter"], "hyperframes")

        # 2) Path traversal in html_entry must be silently rejected (never reads outside project)
        res_trav = orchestrator.render_shot_with_fallback(
            shot={"shot_id": "g02", "duration_s": 2.5, "production_intent": "graphic", "html_entry": "../../etc/passwd"},
            out_rel=Path("clips/g02.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url="http://127.0.0.1:8188",
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
        )
        self.assertFalse(res_trav["ok"])

class V1NativeMediaAndHyperFramesTests(unittest.TestCase):
    def test_probe_native_media_structure(self):
        import probe_env
        nm = probe_env.probe_native_media()
        self.assertIn("tts_backends", nm)
        self.assertIn("ffmpeg_hw_encoders", nm)
        self.assertIn("browsers", nm)
        self.assertIn("hyperframes_cli", nm)
        self.assertIsInstance(nm["ffmpeg_hw_encoders"], list)

    def test_hyperframes_adapter_dry_run_security_and_real_cli_mock(self):
        from adapters.base import ShotRequest
        from adapters.hyperframes_adapter import HyperFramesAdapter
        from adapters.registry import get_adapter

        self.assertEqual(get_adapter("hyperframes", base_dir=ROOT).capabilities().motion_class, "M2_3D_RENDER")
        with tempfile.TemporaryDirectory() as td:
            work = Path(td).resolve()
            html = work / "comp.html"
            html.write_text((ROOT / "assets/workflows/hyperframes_webgl_template.html").read_text(encoding="utf-8"), encoding="utf-8")

            # Dry-run
            ad = HyperFramesAdapter(base_dir=work, composition_path=Path("comp.html"), hyperframes_exe="/usr/bin/true")
            res = ad.generate(ShotRequest("s01", "hud", 4.0, "16:9", Path("out.mp4"), dry_run=True))
            self.assertTrue(res.ok)
            self.assertEqual(res.motion_class, "M2_3D_RENDER")

            # Path traversal block
            bad = HyperFramesAdapter(base_dir=work, composition_path=Path("../escape.html"), hyperframes_exe="/usr/bin/true")
            bad_res = bad.generate(ShotRequest("s01", "hud", 4.0, "16:9", Path("out2.mp4"), dry_run=False))
            self.assertFalse(bad_res.ok)

            # Real execution via mock hyperframes CLI producing a real dynamic MP4 passing Motion Gate v2
            vids = _build_fixture_videos(work)
            mock_hf = _write_mock_cli(work, "mock_hyperframes", vids["real"])
            ad_real = HyperFramesAdapter(base_dir=work, composition_path=Path("comp.html"), hyperframes_exe=str(mock_hf))
            real_res = ad_real.generate(ShotRequest("s01", "webgl scene", 2.5, "16:9", Path("hf_out.mp4"), dry_run=False))
            self.assertTrue(real_res.ok, real_res.to_dict())
            gate = motion_gate.verify_delivery({"shots": [real_res.to_dict()]}, delivery_mode="film", base_dir=work)
            self.assertTrue(gate["passed"], gate)

    def test_v1_guides_and_reusable_templates_present_and_valid(self):
        import ast
        for rel in (
            "references/os-native-media-guide.md",
            "references/blender-script-to-scene-guide.md",
            "references/webgl-hyperframes-guide.md",
        ):
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing {rel}")
            self.assertIn(rel, (ROOT / "SKILL.md").read_text(encoding="utf-8"))

        # Reusable Blender template must be syntactically valid Python
        bpy_src = (ROOT / "assets/workflows/blender_shot_template.py").read_text(encoding="utf-8")
        ast.parse(bpy_src)

        # Reusable HyperFrames/WebGL template must include timeline attrs + deterministic seek hook
        hf_src = (ROOT / "assets/workflows/hyperframes_webgl_template.html").read_text(encoding="utf-8")
        for token in ("data-start", "data-duration", "data-track-index", "__ONYX_SEEK__"):
            self.assertIn(token, hf_src)


    def test_audio_pipeline_generates_honest_srt_and_ducked_bgm_tracks(self):
        from core import audio_pipeline
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            bgm = work / "bgm.wav"
            _ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=2", "-ar", "48000", "-ac", "2", str(bgm))

            def fake_tts(text, out_wav, voice=None):
                out_wav.parent.mkdir(parents=True, exist_ok=True)
                _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-ar", "48000", "-ac", "2", str(out_wav))
                return {"ok": True, "backend": "mock_tts", "path": str(out_wav)}

            shots = [
                {"shot_id": "s01", "duration_s": 5.0, "dialogue": "最後一班車快開了。"},
                {"shot_id": "s02", "duration_s": 4.0, "narration": "雨越下越大。"},
            ]
            # Simulate shortened s01 actual_duration_s = 2.0625s
            records = [
                {"shot_id": "s01", "actual_duration_s": 2.0625},
                {"shot_id": "s02", "actual_duration_s": 2.0625},
            ]
            tracks, srt_path, summary = audio_pipeline.prepare_audio_tracks(
                shots, records, work, bgm_path=bgm, tts_fn=fake_tts
            )
            self.assertEqual(summary["tts_generated"], 2)
            self.assertTrue(summary["bgm_included"])
            self.assertTrue(summary["subtitles_generated"])
            self.assertEqual(len(tracks), 3)
            # Second dialogue starts at honest 2.062s (not 5.0s)
            self.assertAlmostEqual(tracks[1]["start_s"], 2.062, places=2)
            # BGM auto-ducked to 0.22 when dialogue is present
            self.assertEqual(tracks[2]["gain"], 0.22)
            srt_text = srt_path.read_text(encoding="utf-8")
            self.assertIn("最後一班車快開了。", srt_text)
            self.assertIn("00:00:02,", srt_text)


class V1RealMachineHardeningTests(unittest.TestCase):
    """Regression tests for V1 real-machine hardening fixes."""

    def test_t2v_selected_without_start_frame_and_i2v_with_start_frame(self):
        wf_dir = ROOT / "assets" / "workflows"
        profile = {"preferred_workflows": ["wan22_ti2v_5b", "ltx23_i2v"]}
        cands_t2v = hardware_profiles.resolve_workflow_candidates(
            wf_dir, profile, live_models=["wan2.2_ti2v_5B_Q4_K_M.gguf"], has_start_image=False
        )
        self.assertEqual(cands_t2v[0]["stem"], "wan22_t2v_5b")
        self.assertEqual(cands_t2v[0]["matched_model"], "wan2.2_ti2v_5B_Q4_K_M.gguf")

        cands_i2v = hardware_profiles.resolve_workflow_candidates(
            wf_dir, profile, live_models=["wan2.2_ti2v_5B_Q4_K_M.gguf"], has_start_image=True
        )
        self.assertEqual(cands_i2v[0]["stem"], "wan22_ti2v_5b")

    def test_comfyui_gguf_and_clip_vae_live_adaptation(self):
        from adapters.comfyui_adapter import adapt_workflow_to_server
        wf = json.loads((ROOT / "assets/workflows/wan22_t2v_5b.workflow.json").read_text(encoding="utf-8"))
        obj_info = {
            "UnetLoaderGGUF": {"input": {"required": {"unet_name": [["wan2.2_ti2v_5B_Q4_K_M.gguf"]]}}},
            "CLIPLoader": {"input": {"required": {"clip_name": [["umt5_xxl_q4_k_m.safetensors"]]}}},
            "VAELoader": {"input": {"required": {"vae_name": [["wan_2.2_vae_fp16.safetensors"]]}}},
        }
        adapted = adapt_workflow_to_server(wf, obj_info, model_file="wan2.2_ti2v_5B_Q4_K_M.gguf")
        self.assertEqual(adapted["1"]["class_type"], "UnetLoaderGGUF")
        self.assertNotIn("weight_dtype", adapted["1"]["inputs"])
        self.assertEqual(adapted["1"]["inputs"]["unet_name"], "wan2.2_ti2v_5B_Q4_K_M.gguf")
        self.assertEqual(adapted["2"]["inputs"]["clip_name"], "umt5_xxl_q4_k_m.safetensors")
        self.assertEqual(adapted["3"]["inputs"]["vae_name"], "wan_2.2_vae_fp16.safetensors")

    def test_probe_native_media_separates_listed_and_verified_encoders(self):
        nm = probe_env.probe_native_media()
        self.assertIn("listed_hw_encoders", nm)
        self.assertIn("verified_hw_encoders", nm)
        self.assertEqual(nm["ffmpeg_hw_encoders"], nm["verified_hw_encoders"])

    def test_blender_template_no_cylinder_human_and_supports_glb_png_seq(self):
        tpl = (ROOT / "assets/workflows/blender_shot_template.py").read_text(encoding="utf-8")
        self.assertNotIn("SubjectHead", tpl)
        self.assertNotIn("primitive_uv_sphere_add", tpl)
        self.assertIn("--asset-glb", tpl)
        self.assertIn("--asset-fbx", tpl)
        self.assertIn("--png-sequence", tpl)
        self.assertIn("use_overwrite = False", tpl)

    def test_motion_gate_allow_low_motion_detail_and_70_percent_film_guard(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            vids = _build_fixture_videos(base)
            dyn_name = vids["real"].name
            still_name = vids["static"].name

            # 3/4 (75%) real motion + 1 justified detail shot -> PASS with warning
            manifest_ok = {
                "shots": [
                    {"shot_id": "s1", "motion_class": "M3_NEURAL_VIDEO", "adapter": "comfyui", "output_path": dyn_name},
                    {"shot_id": "s2", "motion_class": "M3_NEURAL_VIDEO", "adapter": "comfyui", "output_path": dyn_name},
                    {"shot_id": "s3", "motion_class": "M3_NEURAL_VIDEO", "adapter": "comfyui", "output_path": dyn_name},
                    {
                        "shot_id": "s4",
                        "motion_class": "M3_NEURAL_VIDEO",
                        "adapter": "comfyui",
                        "output_path": still_name,
                        "production_intent": "detail",
                        "allow_low_motion": True,
                        "low_motion_reason": "靜物特寫鐘面停格",
                    },
                ]
            }
            rep_ok = motion_gate.verify_delivery(manifest_ok, delivery_mode="film", base_dir=base, require_content_check=True)
            self.assertTrue(rep_ok["passed"], rep_ok)
            self.assertEqual(rep_ok["content_analysis"]["s4"]["verdict"], "WARN_LOW_MOTION")
            self.assertTrue(rep_ok["warnings"])

            # 1/2 (50%) real motion + 1 justified detail shot -> REJECTED (< 70% guard)
            manifest_low_ratio = {
                "shots": [
                    {"shot_id": "s1", "motion_class": "M3_NEURAL_VIDEO", "adapter": "comfyui", "output_path": dyn_name},
                    {
                        "shot_id": "s2",
                        "motion_class": "M3_NEURAL_VIDEO",
                        "adapter": "comfyui",
                        "output_path": still_name,
                        "production_intent": "detail",
                        "allow_low_motion": True,
                        "low_motion_reason": "靜物特寫",
                    },
                ]
            }
            rep_fail = motion_gate.verify_delivery(manifest_low_ratio, delivery_mode="film", base_dir=base, require_content_check=True)
            self.assertFalse(rep_fail["passed"])
            self.assertEqual(rep_fail["status"], "SLIDESHOW_REJECTED")

            # performance intent CANNOT use allow_low_motion
            manifest_perf = {
                "shots": [
                    {
                        "shot_id": "s1",
                        "motion_class": "M3_NEURAL_VIDEO",
                        "adapter": "comfyui",
                        "output_path": still_name,
                        "production_intent": "performance",
                        "allow_low_motion": True,
                        "low_motion_reason": "試圖繞過",
                    }
                ]
            }
            rep_perf = motion_gate.verify_delivery(manifest_perf, delivery_mode="film", base_dir=base, require_content_check=True)
            self.assertFalse(rep_perf["passed"])

    def test_orchestrator_hyperframes_never_substitutes_live_action(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            probe = {
                "hardware_profile": {"neural_video_capable": False},
                "comfyui": {"reachable": False},
                "blender": {"installed": False},
                "native_media": {"hyperframes_cli": {"installed": True, "path": "/fake/hyperframes"}},
            }
            # Live-action motion shot MUST NOT invoke HyperFrames
            out_motion = orchestrator.render_shot_with_fallback(
                shot={"shot_id": "s01", "duration_s": 3.0, "production_intent": "motion", "action": "Actor walks"},
                out_rel=Path("clips/s01.mp4"),
                base_dir=base,
                probe_report=probe,
                comfy_url="http://127.0.0.1:8188",
                workflows_dir=ROOT / "assets/workflows",
                allow_blender_fallback=False,
            )
            self.assertFalse(out_motion["ok"])
            self.assertEqual(out_motion["attempts"], [])

    def test_duration_budget_planner_and_8gb_chained_rebalance(self):
        from core import budget_planner
        prof_8g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "nvidia", "name": "RTX 3070", "vram_mib": 8192}],
            max_vram_mib=8192,
            physical_ram_mib=32768,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        b8 = budget_planner.plan_duration_budget(30.0, prof_8g)
        self.assertTrue(b8["framepack_eligible"])
        self.assertEqual(b8["primary_recommendation"]["max_frames"], 49)
        self.assertEqual(b8["primary_recommendation"]["recommended_shot_count"], 10)

        prof_amd = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon RX 9060 XT", "vram_mib": 16384}],
            max_vram_mib=16384,
            physical_ram_mib=65536,
            comfy={"reachable": True},
            blender={"installed": False},
            system="Windows",
        )
        b16 = budget_planner.plan_duration_budget(30.0, prof_amd)
        self.assertFalse(b16["framepack_eligible"])
        self.assertEqual(b16["primary_recommendation"]["recommended_shot_count"], 9)

        plan = {"shots": [{"shot_id": "s01", "duration_s": 6.0, "dialogue": "開門吧。", "action": "Walks to door"}]}
        reb = budget_planner.rebalance_shotlist_for_hardware(plan, prof_8g)
        self.assertEqual(reb["rebalance_summary"]["splits_performed"], 1)
        self.assertEqual(len(reb["shots"]), 2)
        self.assertEqual(reb["shots"][0]["shot_id"], "s01_p1")
        self.assertEqual(reb["shots"][1]["shot_id"], "s01_p2")
        self.assertEqual(reb["shots"][1]["chain_from"], "s01_p1")
        self.assertEqual(reb["shots"][0]["dialogue"], "開門吧。")
        self.assertNotIn("dialogue", reb["shots"][1])

    def test_doctor_cli_and_rainy_last_bus_acceptance_fixture(self):
        import doctor
        rep = doctor.run_doctor(comfy_url="http://127.0.0.1:9")
        self.assertEqual(rep["product"], "ONYX DiscFrame V1")
        self.assertTrue(rep["ffmpeg_smoke"]["ok"])
        self.assertIn("duration_budget_30s", rep)
        self.assertGreater(rep["free_disk_gb"], 0.0)

        r = subprocess.run(
            [sys.executable, str(SCRIPTS / "validate_shotlist.py"), str(ROOT / "examples/rainy_last_bus.json")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads((ROOT / "examples/rainy_last_bus.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["shots"]), 11)
        self.assertEqual(sum(s["duration_s"] for s in data["shots"]), 35)


if __name__ == "__main__":
    unittest.main()
