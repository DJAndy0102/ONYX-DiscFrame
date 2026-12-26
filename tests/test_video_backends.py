"""Tests for V1 zero-MCP local video backends, environment prober, and anti-slideshow motion gate."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from adapters.base import ShotRequest
from adapters.blender_adapter import BlenderAdapter
from adapters.comfyui_adapter import ComfyUIAdapter, apply_schema_args, validate_loopback_url
from adapters.registry import get_adapter, list_adapters, list_all_adapters
from core import motion_gate
import probe_env


def _make_real_motion_mp4_bytes() -> bytes:
    """Generate a tiny real-motion MP4 via ffmpeg so mock ComfyUI returns a decodable dynamic clip."""
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "dyn.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=2",
            "-f", "lavfi", "-i", "color=c=red:s=60x90:rate=12:duration=2",
            "-filter_complex", "[0:v][1:v]overlay=x='20+100*t':y='40+25*sin(5*t)'",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out),
        ], check=True)
        return out.read_bytes()


_CACHED_REAL_MP4: bytes | None = None


def _get_real_mp4_bytes() -> bytes:
    global _CACHED_REAL_MP4
    if _CACHED_REAL_MP4 is None:
        _CACHED_REAL_MP4 = _make_real_motion_mp4_bytes()
    return _CACHED_REAL_MP4


class _MockComfyHandler(BaseHTTPRequestHandler):
    available_nodes = {
        "UNETLoader": {"input": {"required": {"unet_name": [["wan2.2_ti2v_5B_Q4_K_M.gguf"]]}}},
        "CLIPLoader": {},
        "VAELoader": {},
        "LoadImage": {},
        "CLIPTextEncode": {},
        "Wan22ImageToVideoLatent": {},
        "KSampler": {},
        "VAEDecode": {},
        "VAEDecodeTiled": {},
        "CreateVideo": {},
        "SaveVideo": {},
    }
    last_submitted_prompt = None
    uploaded_files = []

    def log_message(self, format, *args):
        return

    def _send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/system_stats":
            self._send_json({"devices": [{"name": "Mock GPU 16GB", "vram_total": 16 * 1024**3}]})
        elif self.path == "/object_info":
            self._send_json(self.available_nodes)
        elif self.path.startswith("/history/mock-prompt-1"):
            self._send_json({
                "mock-prompt-1": {
                    "status": {"status_str": "success"},
                    "outputs": {
                        "11": {
                            "videos": [{"filename": "onyx_test.mp4", "subfolder": "", "type": "output"}]
                        }
                    },
                }
            })
        elif self.path.startswith("/view?"):
            mp4 = _get_real_mp4_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(mp4)))
            self.end_headers()
            self.wfile.write(mp4)
        else:
            self._send_json({"error": "not found"}, code=404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if self.path == "/upload/image":
            type(self).uploaded_files.append(len(raw))
            self._send_json({"name": "uploaded_start.png", "subfolder": "", "type": "input"})
        elif self.path == "/prompt":
            data = json.loads(raw.decode("utf-8"))
            type(self).last_submitted_prompt = data.get("prompt")
            self._send_json({"prompt_id": "mock-prompt-1"})
        else:
            self._send_json({"error": "not found"}, code=404)


class VideoBackendsAndMotionGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()

    def test_motion_gate_rejects_slideshow_and_ken_burns(self):
        slideshow = {
            "shots": [
                {
                    "shot_id": "s01",
                    "motion_class": "M1_ANIMATIC_STILLS",
                    "provenance": {"backend": "ken_burns"},
                }
            ]
        }
        report = motion_gate.verify_delivery(slideshow, delivery_mode="film")
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "SLIDESHOW_REJECTED")

        # Same manifest is explicitly allowed in preview mode
        prev = motion_gate.verify_delivery(slideshow, delivery_mode="preview")
        self.assertTrue(prev["passed"])

    def test_motion_gate_rejects_disguised_static_fallback(self):
        disguised = {
            "shots": [
                {
                    "shot_id": "s01",
                    "motion_class": "M3_NEURAL_VIDEO",
                    "provenance": {"backend": "ffmpeg_still", "is_static_image_fallback": True},
                }
            ]
        }
        report = motion_gate.verify_delivery(disguised, delivery_mode="film")
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "SLIDESHOW_REJECTED")

    def test_motion_gate_accepts_m3_and_m2_film_delivery(self):
        # Write real dynamic MP4 clips so full V1 pixel+metadata verification passes
        clip1 = self.base / "s01.mp4"
        clip2 = self.base / "s02.mp4"
        mp4 = _get_real_mp4_bytes()
        clip1.write_bytes(mp4)
        clip2.write_bytes(mp4)
        good = {
            "shots": [
                {
                    "shot_id": "s01",
                    "motion_class": "M3_NEURAL_VIDEO",
                    "output_path": "s01.mp4",
                    "provenance": {"backend": "comfyui_http_loopback"},
                },
                {
                    "shot_id": "s02",
                    "motion_class": "M2_3D_RENDER",
                    "output_path": "s02.mp4",
                    "provenance": {"backend": "blender_headless_cli"},
                },
            ]
        }
        report = motion_gate.verify_delivery(good, delivery_mode="film", base_dir=self.base)
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["content_verification_enabled"])

    def test_motion_gate_cli_exit_codes(self):
        bad_file = self.base / "bad.json"
        bad_file.write_text(json.dumps({
            "shots": [{"shot_id": "s01", "motion_class": "M1_ANIMATIC_STILLS", "provenance": {"backend": "animatic"}}]
        }), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPTS / "core/motion_gate.py"), "--manifest", str(bad_file), "--mode", "film"],
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 1)
        self.assertEqual(json.loads(r.stdout)["status"], "SLIDESHOW_REJECTED")

    def test_loopback_only_ssrf_block(self):
        self.assertEqual(validate_loopback_url("http://127.0.0.1:8188/"), "http://127.0.0.1:8188")
        with self.assertRaises(PermissionError):
            validate_loopback_url("http://example.com:8188")
        with self.assertRaises(PermissionError):
            ComfyUIAdapter(base_dir=self.base, server_url="http://10.0.0.5:8188")

    def test_registry_preserves_builtin_and_exposes_local_engines(self):
        self.assertEqual(list_adapters(), ("animatic",))
        self.assertEqual(list_all_adapters(), ("animatic", "comfyui", "blender", "hyperframes"))
        self.assertEqual(get_adapter("comfyui", base_dir=self.base).capabilities().motion_class, "M3_NEURAL_VIDEO")
        self.assertEqual(get_adapter("blender", base_dir=self.base).capabilities().motion_class, "M2_3D_RENDER")

    def test_workflow_templates_and_schemas_align(self):
        wf_dir = ROOT / "assets/workflows"
        for stem in ("wan22_ti2v_5b", "ltx23_i2v"):
            wf = json.loads((wf_dir / f"{stem}.workflow.json").read_text(encoding="utf-8"))
            schema = json.loads((wf_dir / f"{stem}.schema.json").read_text(encoding="utf-8"))
            injected = apply_schema_args(wf, schema, {"prompt": "rainy Taipei walk", "seed": 7, "frames": 97, "fps": 24})
            p_node = schema["parameters"]["prompt"]["node_id"]
            p_field = schema["parameters"]["prompt"]["field"]
            self.assertEqual(injected[p_node]["inputs"][p_field], "rainy Taipei walk")

    def test_comfyui_adapter_end_to_end_and_director_autodetect(self):
        server = HTTPServer(("127.0.0.1", 0), _MockComfyHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)  # Runs first: stop the loop, then close its socket.

        url = f"http://127.0.0.1:{port}"
        # 1. probe_env detects live loopback ComfyUI server + live models + VRAM
        probed = probe_env.probe_environment(comfy_url=url)
        self.assertTrue(probed["comfyui"]["reachable"])
        self.assertTrue(probed["film_ready"])
        self.assertEqual(probed["recommended_motion_class"], "M3_NEURAL_VIDEO")
        self.assertIn("wan2.2_ti2v_5B_Q4_K_M.gguf", probed["comfyui"]["live_video_models"])
        self.assertEqual(probed["comfyui"]["vram_total_mib"], 16384)

        # 2. ComfyUIAdapter deps_check + generate with uploaded start frame
        plate = self.base / "start.png"
        plate.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        wf_path = ROOT / "assets/workflows/wan22_ti2v_5b.workflow.json"
        sc_path = ROOT / "assets/workflows/wan22_ti2v_5b.schema.json"
        adapter = ComfyUIAdapter(
            base_dir=self.base,
            server_url=url,
            workflow_path=wf_path,
            schema_path=sc_path,
            poll_interval_s=0.05,
            timeout_s=5.0,
        )
        deps = adapter.deps_check()
        self.assertTrue(deps["ok"], deps)

        req = ShotRequest(
            shot_id="s01",
            prompt="Woman walking through rainy Taipei alley",
            duration_s=2.0,
            aspect_ratio="16:9",
            output_path=Path("clips/s01.mp4"),
            ref_files={"start_frame": Path("start.png")},
            seed=123,
        )
        res = adapter.generate(req)
        self.assertTrue(res.ok, res.to_dict())
        self.assertEqual(res.motion_class, "M3_NEURAL_VIDEO")
        self.assertTrue((self.base / "clips/s01.mp4").is_file())
        self.assertEqual(_MockComfyHandler.last_submitted_prompt["4"]["inputs"]["image"], "uploaded_start.png")
        self.assertEqual(_MockComfyHandler.last_submitted_prompt["5"]["inputs"]["text"], "Woman walking through rainy Taipei alley")

        # 3. Verify output passes strict film motion_gate WITH real pixel verification
        gate = motion_gate.verify_delivery({"shots": [res.to_dict()]}, delivery_mode="film", base_dir=self.base)
        self.assertTrue(gate["passed"], gate)

        # 4. director.py --auto-detect unlocks local-video when ComfyUI is reachable
        plan_copy = self.base / "plan.json"
        shutil.copyfile(ROOT / "assets/templates/shotlist.example.json", plan_copy)
        r = subprocess.run(
            [sys.executable, str(SCRIPTS / "director.py"), "--shotlist", "plan.json", "--auto-detect", "--comfy-url", url],
            cwd=self.base, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["motion_gate_status"], "READY_FOR_FILM")
        self.assertIn("local-video", out["host_capabilities"])

    def test_blender_adapter_dry_run_and_path_escape(self):
        script = self.base / "shot.py"
        script.write_text("# blender shot\n", encoding="utf-8")
        adapter = BlenderAdapter(base_dir=self.base, script_path=Path("shot.py"), blender_exe="/usr/bin/blender")
        req = ShotRequest("s01", "dolly shot", 4.0, "16:9", Path("out.mp4"), dry_run=True)
        res = adapter.generate(req)
        self.assertTrue(res.ok)
        self.assertEqual(res.motion_class, "M2_3D_RENDER")

        bad = BlenderAdapter(base_dir=self.base, script_path=Path("../escape.py"), blender_exe="/usr/bin/blender")
        bad_res = bad.generate(ShotRequest("s01", "x", 4.0, "16:9", Path("out2.mp4"), dry_run=False))
        self.assertFalse(bad_res.ok)

    def test_minimal_run_plans_for_ordinary_pcs(self):
        # Case 1: Clean NVIDIA RTX 3070 8GB PC with zero tools installed
        nv_plans = probe_env.build_minimal_run_plans(
            gpus=[{"vendor": "nvidia", "name": "NVIDIA GeForce RTX 3070", "vram_mib": 8192}],
            max_vram_mib=8192,
            comfy={"reachable": False, "installed_dirs": [], "video_models": []},
            blender={"installed": False},
            system="Windows",
        )
        nv_ids = [p["plan_id"] for p in nv_plans]
        self.assertIn("minimal_local_m3_nvidia", nv_ids)
        self.assertIn("minimal_local_m2_blender", nv_ids)
        self.assertIn("zero_install_cloud_m3", nv_ids)

        # Case 2: CPU-only ordinary laptop (no discrete GPU, no tools)
        cpu_plans = probe_env.build_minimal_run_plans(
            gpus=[],
            max_vram_mib=None,
            comfy={"reachable": False, "installed_dirs": [], "video_models": []},
            blender={"installed": False},
            system="Windows",
        )
        cpu_ids = [p["plan_id"] for p in cpu_plans]
        self.assertNotIn("minimal_local_m3_nvidia", cpu_ids)
        self.assertNotIn("minimal_local_m3_amd", cpu_ids)
        self.assertIn("minimal_local_m2_blender", cpu_ids)
        self.assertIn("zero_install_cloud_m3", cpu_ids)


if __name__ == "__main__":
    unittest.main()
