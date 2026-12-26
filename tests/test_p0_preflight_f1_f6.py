"""P0 Preflight Regression Suite (F1-F6): Test-first verification of all six P0 fixes."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

import test_orchestrator_and_content_gate as shared
from core import audio_pipeline, hardware_profiles, motion_gate, orchestrator


class P0BaseCase(unittest.TestCase):
    _start_mock_comfy = shared.V1EndToEndOrchestratorTests._start_mock_comfy

    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.media_dir = Path(cls._td.name).resolve()
        cls.vids = shared._build_fixture_videos(cls.media_dir)
        cls.real_bytes = cls.vids["real"].read_bytes()
        cls.walk_bytes = cls.vids["walk"].read_bytes()
        cls.static_bytes = cls.vids["static"].read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.work = Path(td.name).resolve()

    def _probe_16g(self, comfy=True, models=None, blender_path=None):
        live = models if models is not None else ["wan2.2_ti2v_5B_fp16.safetensors"]
        prof = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "amd", "name": "AMD Radeon RX 9060 XT", "vram_mib": 16384}],
            max_vram_mib=16384,
            physical_ram_mib=65536,
            comfy={"reachable": comfy, "live_video_models": live},
            blender={"installed": blender_path is not None},
            system="Windows",
        )
        return {
            "film_ready": comfy or (blender_path is not None),
            "hardware_profile": prof,
            "comfyui": {"reachable": comfy, "live_video_models": live},
            "blender": {"installed": blender_path is not None, "path": str(blender_path) if blender_path else None},
            "native_media": {"hyperframes_cli": {"installed": False}},
        }


class F1ApprovedCacheAndIsolationTests(P0BaseCase):
    """F1: _approved_clips persistence, 5-dim SHA-256 invalidation, _rejected_clips isolation, retake chaining."""

    def test_f1_approved_clip_preserved_when_later_shot_fails_and_rejected_quarantined(self):
        """Shot 1 passes motion_gate -> saved in out_dir/_approved_clips/. Shot 2 fails motion_gate -> moved to _rejected_clips/, Shot 1 never deleted."""
        # Custom mock CLI for Blender returning real motion for s01, then static for s02
        log_file = self.work / "blender_calls.json"
        script_cli = self.work / "mock_blender.py"
        script_cli.write_text(
            "#!/usr/bin/env python3\n"
            "import json, pathlib, shutil, sys\n"
            f"log = pathlib.Path({str(log_file)!r})\n"
            "calls = json.loads(log.read_text()) if log.exists() else []\n"
            "calls.append(sys.argv[1:])\n"
            "log.write_text(json.dumps(calls))\n"
            "out = sys.argv[sys.argv.index('--output') + 1]\n"
            f"clips = [{str(self.vids['real'])!r}, {str(self.vids['static'])!r}]\n"
            "shutil.copyfile(clips[min(len(calls) - 1, 1)], out)\n",
            encoding="utf-8",
        )
        cli = script_cli
        if sys.platform == "win32":
            cli = self.work / "mock_blender.cmd"
            cli.write_text(f'@echo off\r\n"{sys.executable}" "{script_cli}" %*\r\n', encoding="utf-8")
        else:
            script_cli.chmod(0o755)

        scene = self.work / "custom_scene.py"
        scene.write_text("# custom scene\nx = 1\n", encoding="utf-8")
        plan = {
            "shots": [
                {"shot_id": "s01", "duration_s": 2.5, "aspect_ratio": "16:9", "action": "Hero enters"},
                {"shot_id": "s02", "duration_s": 2.5, "aspect_ratio": "16:9", "action": "Hero turns"},
            ]
        }
        out_dir = self.work / "out_f1"
        probe = self._probe_16g(comfy=False, blender_path=cli)
        with mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=probe):
            res = orchestrator.execute_production(
                plan=plan,
                base_dir=self.work,
                out_dir=out_dir,
                blender_script=scene,
                allow_blender_fallback=True,
            )
        self.assertFalse(res["ok"])
        approved_dir = out_dir / "_approved_clips"
        rejected_dir = out_dir / "_rejected_clips"
        self.assertTrue((approved_dir / "s01.mp4").is_file(), "Approved s01.mp4 must persist outside staging_dir")
        self.assertTrue((approved_dir / "s01.meta.json").is_file(), "Approved s01.meta.json must persist")
        rejected_mp4s = list(rejected_dir.glob("*s02*.mp4"))
        self.assertTrue(rejected_mp4s, "Failed s02 clip must be quarantined in _rejected_clips/")

    def test_f1_five_dimensional_composite_hash_reuse_and_invalidation(self):
        """All 5 dimensions identical -> cache hit (0 engine calls). Changing any 1 of the 5 dimensions -> cache invalidated."""
        self.assertTrue(hasattr(motion_gate, "MOTION_GATE_VERSION"))
        base_dims = {
            "shot_spec": {"shot_id": "s01", "prompt": "walk in rain", "duration_s": 2.5, "camera_move": "dolly_in"},
            "workflow_and_model": {"workflow_sha256": "wf_hash_1", "model_name": "wan2.2_ti2v_5B_fp16.safetensors"},
            "bound_assets": {"start_frame": "asset_sha_1"},
            "render_params": {"width": 832, "height": 480, "fps": 24, "steps": 16, "frames": 61, "seed": 42},
            "motion_gate_version": motion_gate.MOTION_GATE_VERSION,
        }
        h0 = orchestrator.compute_five_dim_hash(**base_dims)["composite_sha256"]
        self.assertEqual(h0, orchestrator.compute_five_dim_hash(**copy.deepcopy(base_dims))["composite_sha256"])

        mutations = [
            ("dim1_shot_spec", lambda d: d["shot_spec"].update(camera_move="pan")),
            ("dim2_workflow_model", lambda d: d["workflow_and_model"].update(model_name="wan2.2_ti2v_5B_Q4_K_M.gguf")),
            ("dim3_bound_assets", lambda d: d["bound_assets"].update(start_frame="asset_sha_changed")),
            ("dim4_render_params", lambda d: d["render_params"].update(seed=43)),
            ("dim5_gate_version", lambda d: d.update(motion_gate_version="9.9.9-new")),
        ]
        for label, mutate in mutations:
            d2 = copy.deepcopy(base_dims)
            mutate(d2)
            h_mut = orchestrator.compute_five_dim_hash(**d2)["composite_sha256"]
            self.assertNotEqual(h0, h_mut, f"{label} mutation must change 5-dim composite hash")

        # End-to-end cache hit & invalidation on resume
        url, state = self._start_mock_comfy(mode="normal")
        probe = self._probe_16g(comfy=True)
        plan = {"shots": [{"shot_id": "s01", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Walk", "seed": 7}]}
        out_dir = self.work / "out_cache"
        with mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=probe):
            r1 = orchestrator.execute_production(
                plan=plan, base_dir=self.work, out_dir=out_dir, comfy_url=url,
                allow_blender_fallback=False, comfy_poll_s=0.02, overwrite=True,
            )
            self.assertTrue(r1["ok"], r1)
            self.assertEqual(len(state["submits"]), 1)

            # Second run with identical 5 dimensions -> reuses _approved_clips/s01.mp4 (0 new ComfyUI submits!)
            r2 = orchestrator.execute_production(
                plan=plan, base_dir=self.work, out_dir=out_dir, comfy_url=url,
                allow_blender_fallback=False, comfy_poll_s=0.02, overwrite=True,
            )
            self.assertTrue(r2["ok"], r2)
            self.assertEqual(len(state["submits"]), 1, "Identical 5-dim cache hit must spend 0 ComfyUI submits")

            # Mutate dim 5 (MOTION_GATE_VERSION) -> must invalidate cache and submit again
            with mock.patch.object(motion_gate, "MOTION_GATE_VERSION", "2.99.0-test"):
                r3 = orchestrator.execute_production(
                    plan=plan, base_dir=self.work, out_dir=out_dir, comfy_url=url,
                    allow_blender_fallback=False, comfy_poll_s=0.02, overwrite=True,
                )
                self.assertTrue(r3["ok"], r3)
                self.assertEqual(len(state["submits"]), 2, "MOTION_GATE_VERSION bump must invalidate cache")

    def test_f1_retake_chains_from_approved_upstream_clip_and_blocks_rejected_assembly(self):
        """--retake s02 resolves chain_from='previous'/'s01' using _approved_clips/s01.mp4; assemble gate blocks unapproved/rejected clips."""
        url, state = self._start_mock_comfy(mode="normal")
        probe = self._probe_16g(comfy=True)
        plan = {
            "shots": [
                {"shot_id": "s01", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Bus arrives", "seed": 11},
                {"shot_id": "s02", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Door opens", "chain_from": "previous", "seed": 12},
            ]
        }
        out_dir = self.work / "out_retake"
        with mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=probe):
            r_init = orchestrator.execute_production(
                plan=plan, base_dir=self.work, out_dir=out_dir, comfy_url=url,
                allow_blender_fallback=False, comfy_poll_s=0.02,
            )
            self.assertTrue(r_init["ok"], r_init)
            self.assertEqual(len(state["submits"]), 2)

            # Retake ONLY s02 (which has chain_from="previous" -> s01 in _approved_clips)
            plan_retake = copy.deepcopy(plan)
            plan_retake["shots"][1]["seed"] = 99
            r_retake = orchestrator.execute_production(
                plan=plan_retake, base_dir=self.work, out_dir=out_dir, comfy_url=url,
                allow_blender_fallback=False, selected_shots=["s02"], overwrite=True, comfy_poll_s=0.02,
            )
            self.assertTrue(r_retake["ok"], r_retake)
            # Only s02 was re-submitted (total submits 2 + 1 = 3), and it received s01's extracted last frame (node "4" LoadImage)!
            self.assertEqual(len(state["submits"]), 3)
            self.assertIn("4", state["submits"][2])

        # Verify pre-assembly gate rejects any clip from _rejected_clips or with tampered hash
        rejected_dir = out_dir / "_rejected_clips"
        rejected_dir.mkdir(parents=True, exist_ok=True)
        bad_clip = rejected_dir / "s02_rejected.mp4"
        bad_clip.write_bytes(self.static_bytes)
        with self.assertRaisesRegex(RuntimeError, "UNAPPROVED_CLIP_BLOCKED"):
            orchestrator.verify_approved_assembly_inputs(
                clip_paths=[out_dir / "_approved_clips" / "s01.mp4", bad_clip],
                shot_ids=["s01", "s02"],
                approved_dir=out_dir / "_approved_clips",
                rejected_dir=rejected_dir,
            )


    def test_retake_refuses_stale_approved_source_outside_selected_shots(self):
        url, state = self._start_mock_comfy(mode="normal")
        plan = {"shots": [
            {"shot_id": "s01", "duration_s": 2.0, "action": "Bus arrives"},
            {"shot_id": "s02", "duration_s": 2.0, "action": "Door opens", "chain_from": "s01"},
        ]}
        out_dir = self.work / "out_partial_retake"
        args = {"base_dir": self.work, "out_dir": out_dir, "comfy_url": url,
                "allow_blender_fallback": False, "comfy_poll_s": 0.02, "overwrite": True}
        with mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=self._probe_16g()):
            original = orchestrator.execute_production({"shots": plan["shots"][:1]}, **args)
            self.assertTrue(original["ok"], original)
            plan["shots"].append({"shot_id": "s03", "duration_s": 2.0, "action": "Bus departs"})
            plan["shots"][0]["action"] = "A different bus arrives"
            retake = orchestrator.execute_production(plan, selected_shots=["s02"], **args)
        self.assertFalse(retake["ok"], retake)
        self.assertEqual(retake["failures"][0]["code"], "CHAIN_SOURCE_UNAVAILABLE")
        self.assertEqual(len(state["submits"]), 1)


class F2ModelMatchingAndWorkflowCapabilitiesTests(P0BaseCase):
    """F2: Strict allowed_model_patterns, /object_info version check, --comfy-timeout, frame_step/size_multiple, format unbinding, UNKNOWN_FIELD."""

    def test_f2_workflow_schemas_and_ltx23_32_multiple(self):
        wf_dir = ROOT / "assets" / "workflows"
        for stem, expected_step in (("wan22_t2v_5b", 4), ("wan22_ti2v_5b", 4), ("ltx23_i2v", 8)):
            sc = json.loads((wf_dir / f"{stem}.schema.json").read_text(encoding="utf-8"))
            for key in ("allowed_model_patterns", "frame_step", "size_multiple", "default_timeout_s", "accepted_formats"):
                self.assertIn(key, sc, f"{stem}.schema.json missing {key}")
            self.assertEqual(sc["frame_step"], expected_step)
            self.assertTrue(sc["allowed_model_patterns"])
            self.assertTrue(sc["accepted_formats"])

        ltx_sc = json.loads((wf_dir / "ltx23_i2v.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(ltx_sc["size_multiple"], 32)
        ltx_wf = json.loads((wf_dir / "ltx23_i2v.workflow.json").read_text(encoding="utf-8"))
        w = ltx_wf["5"]["inputs"]["width"]
        h = ltx_wf["5"]["inputs"]["height"]
        length = ltx_wf["5"]["inputs"]["length"]
        self.assertEqual(w % 32, 0, f"LTX width {w} must be divisible by 32")
        self.assertEqual(h % 32, 0, f"LTX height {h} must be divisible by 32")
        self.assertEqual((length - 1) % 8, 0, f"LTX frames {length} must be 8n+1")

    def test_f2_strict_model_pattern_matching_blocks_cross_size_and_cross_version(self):
        # Wan 2.2 5B must NOT match 14B or Wan 2.1
        self.assertIsNone(hardware_profiles.match_live_model_for_workflow(
            "wan22_t2v_5b", ["wan2.2_t2v_14B_fp8.safetensors", "wan2.1_t2v_1.3B.safetensors", "wan2.1_i2v_14B.gguf"]
        ))
        self.assertEqual(
            hardware_profiles.match_live_model_for_workflow(
                "wan22_t2v_5b", ["wan2.2_t2v_14B_fp8.safetensors", "wan2.2_ti2v_5B_Q4_K_M.gguf"]
            ),
            "wan2.2_ti2v_5B_Q4_K_M.gguf",
        )
        # LTX-2.3 must NOT match LTX-2.5 or LTX-2.0
        self.assertIsNone(hardware_profiles.match_live_model_for_workflow(
            "ltx23_i2v", ["ltx-2.5-22b-distilled.safetensors", "ltxv-2b-0.9.6.safetensors", "ltx-2.0-dev.safetensors"]
        ))
        self.assertEqual(
            hardware_profiles.match_live_model_for_workflow(
                "ltx23_i2v", ["ltx-2.5-distilled.safetensors", "ltx-2.3-22b-distilled.safetensors"]
            ),
            "ltx-2.3-22b-distilled.safetensors",
        )
        # When live server only has incompatible 14B / LTX-2.5 models, orchestrator stops cleanly with 0 submits
        url, state = self._start_mock_comfy(mode="normal")
        probe = self._probe_16g(comfy=True, models=["wan2.2_t2v_14B_fp8.safetensors", "ltx-2.5-distilled.safetensors"])
        res = orchestrator.render_shot_with_fallback(
            shot={"shot_id": "s01", "duration_s": 2.0, "action": "Walk"},
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url=url,
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "MODEL_MISMATCH_OR_MISSING")
        self.assertEqual(len(state["submits"]), 0)

    def test_f2_adapt_workflow_forbids_cross_version_vae_clip_unet_ckpt(self):
        from adapters.comfyui_adapter import adapt_workflow_to_server, find_incompatible_workflow_models
        wf = json.loads((ROOT / "assets/workflows/wan22_t2v_5b.workflow.json").read_text(encoding="utf-8"))
        # Server only has Wan 2.1 VAE and Flux T5 (not Wan 2.2 VAE or umt5)
        bad_obj_info = {
            "UNETLoader": {"input": {"required": {"unet_name": [["wan2.1_t2v_14B.safetensors"]]}}},
            "CLIPLoader": {"input": {"required": {"clip_name": [["t5xxl_fp16.safetensors", "gemma_2b.safetensors"]]}}},
            "VAELoader": {"input": {"required": {"vae_name": [["wan2.1_vae.safetensors", "ae.safetensors"]]}}},
        }
        adapted = adapt_workflow_to_server(wf, bad_obj_info)
        # Must NOT swap wan2.2_vae.safetensors to wan2.1_vae.safetensors!
        self.assertEqual(adapted["3"]["inputs"]["vae_name"], "wan2.2_vae.safetensors")
        self.assertEqual(adapted["2"]["inputs"]["clip_name"], "umt5_xxl_fp8_e4m3fn_scaled.safetensors")
        missing_models = find_incompatible_workflow_models(adapted, bad_obj_info)
        self.assertTrue(any("VAELoader" in m for m in missing_models))
        self.assertTrue(any("CLIPLoader" in m for m in missing_models))
        self.assertTrue(any("UNETLoader" in m for m in missing_models))

    def test_f2_comfy_timeout_cli_and_schema_default_and_frame_step_8n1(self):
        import director
        # Frame step alignment: 4n+1 and 8n+1
        self.assertEqual(hardware_profiles.align_frames_step(50, frame_step=4), 49)
        self.assertEqual(hardware_profiles.align_frames_step(50, frame_step=8), 49)  # 8*6 + 1 = 49
        self.assertEqual(hardware_profiles.align_frames_step(55, frame_step=8), 49)
        self.assertEqual(hardware_profiles.align_frames_step(57, frame_step=8), 57)  # 8*7 + 1 = 57
        self.assertEqual(hardware_profiles.align_frames_step(3, frame_step=8), 9)

        # Verify director.py --comfy-timeout threads into orchestrator.execute_production
        plan = json.loads((ROOT / "assets/templates/shotlist.example.json").read_text(encoding="utf-8"))
        plan["shots"] = plan["shots"][:1]
        plan_file = self.work / "p.json"
        plan_file.write_text(json.dumps(plan), encoding="utf-8")
        captured = {}

        def fake_exec(**kwargs):
            captured.update(kwargs)
            return {"ok": False, "status": "BLOCKED_NO_VIDEO_BACKEND", "user_notice": "stop"}

        with mock.patch.object(orchestrator, "execute_production", side_effect=fake_exec), \
             mock.patch.object(director.probe_env, "probe_environment", return_value=self._probe_16g(comfy=True)), \
             mock.patch.object(sys, "argv", ["director.py", "--base-dir", str(self.work), "--shotlist", "p.json", "--render", "out_t", "--comfy-timeout", "345.5"]):
            _res, rc = director.main()
        self.assertEqual(rc, 1)
        self.assertEqual(captured.get("comfy_timeout_s"), 345.5)

    def test_f2_format_unbinding_allows_12gb_and_8gb_int8_fp8_safetensors(self):
        # 12GB VRAM (< 14GB) no longer forces requires_gguf=True
        prof_12g = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "nvidia", "name": "RTX 3060 12GB", "vram_mib": 12288}],
            max_vram_mib=12288,
            physical_ram_mib=32768,
            comfy={"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_fp16.safetensors"]},
            blender={"installed": False},
            system="Windows",
        )
        self.assertFalse(prof_12g["requires_gguf"])

        # 8GB VRAM with int8 quantized safetensors is allowed (requires_gguf=False, no NEEDS_GGUF_MODEL block)
        prof_8g_int8 = hardware_profiles.select_hardware_profile(
            gpus=[{"vendor": "nvidia", "name": "RTX 3070 8GB", "vram_mib": 8192}],
            max_vram_mib=8192,
            physical_ram_mib=32768,
            comfy={"reachable": True, "live_video_models": ["wan2.2_ti2v_5B_int8.safetensors"]},
            blender={"installed": False},
            system="Windows",
        )
        self.assertFalse(prof_8g_int8["requires_gguf"])

    def test_f2_validate_shotlist_emits_nonblocking_unknown_field_warning(self):
        import validate_shotlist
        plan = json.loads((ROOT / "assets/templates/shotlist.example.json").read_text(encoding="utf-8"))
        plan["custom_top_extra"] = 123
        plan["project"]["director_mood"] = "noir"
        plan["shots"][0]["camera_lens_brand"] = "Cooke"
        errors, warnings = validate_shotlist.validate(plan)
        self.assertEqual(errors, [], f"UNKNOWN_FIELD must NOT block with error: {errors}")
        unk = [w for w in warnings if w["code"] == "UNKNOWN_FIELD"]
        self.assertEqual(len(unk), 3, warnings)


class F3LastFrameAudioAndSrtSyncTests(P0BaseCase):
    """F3: True last-frame extraction (frame 95 of 96), audio_source enum & anti-double-vocal routing, ffprobe SRT sync."""

    def test_f3_extract_last_frame_gets_frame_95_of_96(self):
        # Synthesize 96-frame clip at 24fps where frame i (0..95) has uniform grayscale luminance i*2 (frame 95 -> 190)
        raw_frames = b"".join(bytes([i * 2]) * (64 * 64) for i in range(96))
        raw_path = self.work / "seq96.raw"
        raw_path.write_bytes(raw_frames)
        mp4_path = self.work / "seq96.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "gray", "-s", "64x64", "-r", "24",
            "-i", str(raw_path),
            "-c:v", "libx264", "-crf", "0", "-pix_fmt", "yuv444p",
            str(mp4_path),
        ], check=True)

        out_png = self.work / "last_frame.png"
        ok = orchestrator._extract_last_frame(mp4_path, out_png)
        self.assertTrue(ok)
        decoded = subprocess.check_output([
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-i", str(out_png), "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ])
        extracted_idx = round(decoded[0] / 2)
        self.assertEqual(extracted_idx, 95, f"Expected frame 95 (0-indexed of 96), got frame {extracted_idx}")

    def test_f3_audio_source_schema_and_anti_double_vocal_routing(self):
        import array, math, assemble, schema_check
        schema = json.loads((ROOT / "schemas/shotlist.schema.json").read_text(encoding="utf-8"))
        spec = schema["properties"]["shots"]["items"]["properties"].get("audio_source")
        self.assertIsNotNone(spec, "audio_source missing from shotlist.schema.json")
        self.assertEqual(spec["enum"], ["native", "tts", "mute"])

        plan = json.loads((ROOT / "assets/templates/shotlist.example.json").read_text(encoding="utf-8"))
        plan["shots"][0]["audio_source"] = "native"
        plan["shots"][1]["audio_source"] = "tts"
        plan["shots"][2]["audio_source"] = "mute"
        self.assertEqual(schema_check.shotlist_issues(plan), [])

        # Build 3 synthetic clips WITH embedded 440Hz native audio stream (1.2s each)
        clips = []
        records = []
        for idx, sid in enumerate(("s01", "s02", "s03"), 1):
            cpath = self.work / f"{idx:03d}_{sid}.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=navy:s=96x64:r=24:d=1.2",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2",
                str(cpath),
            ], check=True)
            clips.append(cpath)
            records.append({"shot_id": sid, "output_path": cpath.name, "actual_duration_s": 1.2})

        tts_calls = []

        def fake_tts(text, out_wav, voice=None):
            tts_calls.append(text)
            out_wav.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=0.8",
                "-ar", "48000", "-ac", "2", str(out_wav),
            ], check=True)
            return {"ok": True, "backend": "mock_tts", "path": str(out_wav)}

        shots = [
            {"shot_id": "s01", "duration_s": 1.2, "dialogue": "Native vocal line", "audio_source": "native"},
            {"shot_id": "s02", "duration_s": 1.2, "dialogue": "TTS vocal line", "audio_source": "tts"},
            {"shot_id": "s03", "duration_s": 1.2, "dialogue": "Muted line", "audio_source": "mute"},
        ]
        tracks, _srt, summary = audio_pipeline.prepare_audio_tracks(shots, records, self.work, tts_fn=fake_tts)
        # Only s02 ("tts") must call TTS! s01 ("native") and s03 ("mute") skip TTS.
        self.assertEqual(tts_calls, ["TTS vocal line"])
        self.assertEqual(summary["tts_generated"], 1)

        policy_clips = audio_pipeline.apply_clip_audio_policy(shots, clips, self.work)
        master = self.work / "master_audio_test.mp4"
        assemble.assemble(policy_clips, master, tracks=tracks, original_gain=1.0, reencode=True, overwrite=True)

        def freq_amp(hz: int, start_s: float, end_s: float) -> float:
            raw = subprocess.check_output([
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-ss", str(start_s), "-i", str(master), "-t", str(end_s - start_s),
                "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
            ])
            pcm = array.array("h")
            pcm.frombytes(raw)
            return 2 * abs(sum(
                x * complex(math.cos(2 * math.pi * hz * i / 48000), math.sin(2 * math.pi * hz * i / 48000))
                for i, x in enumerate(pcm)
            )) / max(1, len(pcm))

        # Shot 1 (0.1..0.9s, native): 440Hz native present, 880Hz TTS absent
        self.assertGreater(freq_amp(440, 0.15, 0.85), 500)
        self.assertLess(freq_amp(880, 0.15, 0.85), 100)
        # Shot 2 (1.35..1.95s, tts): 880Hz TTS present, 440Hz native stripped (no double vocal!)
        self.assertGreater(freq_amp(880, 1.35, 1.95), 500)
        self.assertLess(freq_amp(440, 1.35, 1.95), 100)
        # Shot 3 (2.55..3.35s, mute): both 440Hz and 880Hz silent
        self.assertLess(freq_amp(440, 2.55, 3.35), 100)
        self.assertLess(freq_amp(880, 2.55, 3.35), 100)

    def test_f3_subtitles_use_ffprobe_measured_durations_without_drift(self):
        # Create real 2.40s clip on disk while record claims nominal actual_duration_s=4.50s
        c1 = self.work / "c1.mp4"
        c2 = self.work / "c2.mp4"
        for c in (c1, c2):
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:r=20:d=2.4",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c),
            ], check=True)
        shots = [
            {"shot_id": "s01", "duration_s": 5.0, "dialogue": "第一句"},
            {"shot_id": "s02", "duration_s": 5.0, "dialogue": "第二句"},
        ]
        records = [
            {"shot_id": "s01", "output_path": "c1.mp4", "actual_duration_s": 4.5},
            {"shot_id": "s02", "output_path": "c2.mp4", "actual_duration_s": 4.5},
        ]
        _tracks, srt_path, _sum = audio_pipeline.prepare_audio_tracks(
            shots, records, self.work, tts_fn=lambda *a, **k: {"ok": False}
        )
        srt_text = srt_path.read_text(encoding="utf-8")
        # Second cue must start around 00:00:02,450 (ffprobe 2.40s + 0.05s), NOT 00:00:04,550!
        self.assertIn("00:00:02,4", srt_text, f"SRT drifted to nominal duration instead of ffprobe measured_durs:\n{srt_text}")


class F4MotionGateAndCalibrationTests(P0BaseCase):
    """F4: 14s tail-freeze detection (no 8s blind spot), performance low-motion + <0.15 hard block, pan/zoom warning, decode cache, calibration suite."""

    def test_f4_14s_video_with_last_6s_frozen_is_caught(self):
        # First 8s moving + last 6s frozen = 14s clip (previously invisible due to 48 frames @ 6fps = 8s blind spot!)
        part_move = self.work / "move8.mp4"
        part_freeze = self.work / "freeze6.mp4"
        last_still = self.work / "freeze_still.png"
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=8",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(part_move),
        ], check=True)
        orchestrator._extract_last_frame(part_move, last_still)
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(last_still), "-t", "6", "-r", "12",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(part_freeze),
        ], check=True)
        concat_list = self.work / "c14.txt"
        concat_list.write_text(f"file '{part_move.name}'\nfile '{part_freeze.name}'\n", encoding="utf-8")
        clip14 = self.work / "tail_frozen_14s.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip14),
        ], check=True)

        res = motion_gate.analyze_video_content(clip14)
        self.assertFalse(res["ok"], f"14s clip with last 6s frozen must be rejected, got: {res}")
        self.assertEqual(res["code"], "SLIDESHOW_REJECTED")

    def test_f4_performance_low_motion_exemption_and_hard_freeze_block(self):
        # Synthesize a restrained close-up performance clip with subtle micro-motion (0.15 <= mean_mad < 0.70)
        subtle_clip = self.work / "subtle_acting.mp4"
        plate = self.media_dir / "plate.png"
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(plate),
            "-f", "lavfi", "-i", "color=c=white:s=28x28:rate=12:duration=2.5",
            "-filter_complex", "[0:v][1:v]overlay=x='140+6*sin(3*t)':y='80+4*cos(2*t)':shortest=1",
            "-t", "2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(subtle_clip),
        ], check=True)
        raw_analysis = motion_gate.analyze_video_content(subtle_clip, shot_intent="performance")
        self.assertGreaterEqual(raw_analysis["metrics"]["mean_mad"], 0.15)
        self.assertLess(raw_analysis["metrics"]["non_cut_mean_mad"], 0.70)

        shutil.copyfile(self.vids["real"], self.work / "real.mp4")
        shutil.copyfile(self.vids["static"], self.work / "dead_static.mp4")

        # 1) 3 real motion + 1 restrained performance (mean_mad >= 0.15) with allow_low_motion -> PASS with WARN_LOW_MOTION
        manifest_ok = {
            "shots": [
                {"shot_id": "s1", "motion_class": "M3_NEURAL_VIDEO", "adapter": "comfyui", "output_path": "real.mp4"},
                {"shot_id": "s2", "motion_class": "M3_NEURAL_VIDEO", "adapter": "comfyui", "output_path": "real.mp4"},
                {"shot_id": "s3", "motion_class": "M3_NEURAL_VIDEO", "adapter": "comfyui", "output_path": "real.mp4"},
                {
                    "shot_id": "s4",
                    "motion_class": "M3_NEURAL_VIDEO",
                    "adapter": "comfyui",
                    "output_path": "subtle_acting.mp4",
                    "production_intent": "performance",
                    "allow_low_motion": True,
                    "low_motion_reason": "克制近景微表情呼吸表演",
                },
            ]
        }
        rep_ok = motion_gate.verify_delivery(manifest_ok, delivery_mode="film", base_dir=self.work)
        self.assertTrue(rep_ok["passed"], rep_ok)
        self.assertEqual(rep_ok["content_analysis"]["s4"]["verdict"], "WARN_LOW_MOTION")

        # 2) Same 3 real motion + 1 completely frozen performance (mean_mad < 0.15) -> HARD REJECTED!
        manifest_frozen = copy.deepcopy(manifest_ok)
        manifest_frozen["shots"][3]["output_path"] = "dead_static.mp4"
        rep_frozen = motion_gate.verify_delivery(manifest_frozen, delivery_mode="film", base_dir=self.work)
        self.assertFalse(rep_frozen["passed"], "Complete freeze (mean_mad < 0.15) on performance must be hard-rejected")

    def test_f4_declared_camera_pan_zoom_downgrades_to_warning_while_undeclared_blocks(self):
        # Declared pan/zoom on M3 engine -> PASS with warning + measured metrics
        for move, clip_key in (("pan", "pan"), ("zoom", "kenburns"), ("dolly_zoom", "kenburns")):
            shot = {
                "shot_id": "s01",
                "motion_class": "M3_NEURAL_VIDEO",
                "output_path": self.vids[clip_key].name,
                "camera_move": move,
                "provenance": {"backend": "comfyui_http_loopback"},
            }
            rep = motion_gate.verify_delivery({"shots": [shot]}, delivery_mode="film", base_dir=self.media_dir)
            self.assertTrue(rep["passed"], f"Declared {move} on M3 must downgrade to warning: {rep}")
            self.assertTrue(rep["warnings"])
            self.assertIn("residual_ratio", rep["warnings"][0])

        # Undeclared camera_move (e.g. locked_off or omitted) on same pan clip -> still HARD REJECTED
        undeclared = {
            "shot_id": "s01",
            "motion_class": "M3_NEURAL_VIDEO",
            "output_path": self.vids["pan"].name,
            "camera_move": "locked_off",
            "provenance": {"backend": "comfyui_http_loopback"},
        }
        rep_bad = motion_gate.verify_delivery({"shots": [undeclared]}, delivery_mode="film", base_dir=self.media_dir)
        self.assertFalse(rep_bad["passed"])
        self.assertEqual(rep_bad["status"], "SLIDESHOW_REJECTED")

    def test_f4_content_analysis_hash_cache_avoids_duplicate_ffmpeg_decoding(self):
        motion_gate._CONTENT_ANALYSIS_CACHE.clear()
        clip = self.work / "cached_real.mp4"
        shutil.copyfile(self.vids["real"], clip)
        shot_rec = {
            "shot_id": "s01",
            "motion_class": "M3_NEURAL_VIDEO",
            "output_path": "cached_real.mp4",
            "provenance": {"backend": "comfyui_http_loopback"},
        }
        orig_decode = motion_gate._decode_gray_frames
        call_counter = {"count": 0}

        def counting_decode(*args, **kwargs):
            call_counter["count"] += 1
            return orig_decode(*args, **kwargs)

        with mock.patch.object(motion_gate, "_decode_gray_frames", side_effect=counting_decode):
            issues1, analysis1 = motion_gate.verify_shot_motion(shot_rec, delivery_mode="film", base_dir=self.work)
            self.assertEqual(issues1, [])
            first_decodes = call_counter["count"]
            self.assertGreater(first_decodes, 0)

            shot_rec["content_analysis"] = analysis1
            rep2 = motion_gate.verify_delivery({"shots": [shot_rec]}, delivery_mode="film", base_dir=self.work)
            self.assertTrue(rep2["passed"])
            self.assertEqual(call_counter["count"], first_decodes, "Unchanged clip must hit hash cache with 0 extra FFmpeg decodes")

    def test_f4_qc_calibration_benchmark_suite(self):
        cal_script = ROOT / "benchmarks" / "qc_calibration" / "calibrate.py"
        self.assertTrue(cal_script.is_file(), "benchmarks/qc_calibration/calibrate.py must exist")
        r = subprocess.run(
            [sys.executable, str(cal_script), "--json"],
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(r.stdout)
        self.assertTrue(report["all_matched_expected"], report)
        self.assertIn("校準集通過率僅代表該批樣本基準，不代表對所有真實影片零誤判", report["disclaimer"])


class F5ThreeClassRetryAndFingerprintTests(P0BaseCase):
    """F5: 3-class retry (env=0 retry, OOM=ladder, black/freeze=seed+1 only without prompt mutation, gate_dispute->quarantine 0 retry), fingerprint dedup, hard cap <=3."""

    def test_f5_env_or_config_errors_stop_with_zero_retries(self):
        # 1) Non-loopback URL -> 0 retries, immediate ENV_OR_CONFIG_ERROR
        probe = self._probe_16g(comfy=True)
        out_non_loop = orchestrator.render_shot_with_fallback(
            shot={"shot_id": "s01", "duration_s": 2.0, "action": "Walk"},
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url="http://192.168.1.50:8188",
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
        )
        self.assertFalse(out_non_loop["ok"])
        self.assertEqual(out_non_loop["failure_category"], "ENV_OR_CONFIG_ERROR")
        self.assertEqual(out_non_loop["generations_used"], 0)

        # 2) Connection refused / server unreachable during render -> 0 retries (does NOT iterate all 3 ladder steps)
        out_conn = orchestrator.render_shot_with_fallback(
            shot={"shot_id": "s01", "duration_s": 2.0, "action": "Walk"},
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url="http://127.0.0.1:19",
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
        )
        self.assertFalse(out_conn["ok"])
        self.assertEqual(out_conn["failure_category"], "ENV_OR_CONFIG_ERROR")
        self.assertEqual(out_conn["generations_used"], 0)

    def test_f5_pure_freeze_retries_by_incrementing_seed_only_without_mutating_prompt_and_caps_at_3(self):
        url, state = self._start_mock_comfy(mode="spoof_static")
        probe = self._probe_16g(comfy=True)
        original_shot = {
            "shot_id": "s01",
            "duration_s": 2.0,
            "aspect_ratio": "16:9",
            "camera_move": "locked_off",
            "action": "Protagonist stands in rain",
            "prompt": "Exact authored director prompt that must never change.",
            "seed": 100,
        }
        shot_input = copy.deepcopy(original_shot)
        out = orchestrator.render_shot_with_fallback(
            shot=shot_input,
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url=url,
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
            comfy_poll_s=0.02,
            max_generations=99,  # Even if caller passes 99, hard cap <= 3 must hold!
        )
        self.assertFalse(out["ok"])
        self.assertEqual(shot_input, original_shot, "Shot dict must never be mutated during retries")
        self.assertEqual(len(state["submits"]), 3, "Frozen clip must retry up to HARD_GENERATION_CAP=3")
        self.assertLessEqual(out["generations_used"], 3)

        seeds = [sub["8"]["inputs"]["seed"] for sub in state["submits"]]
        widths = [sub["7"]["inputs"]["width"] for sub in state["submits"]]
        prompts = [sub["5"]["inputs"]["text"] for sub in state["submits"]]
        self.assertEqual(seeds, [100, 101, 102], "Freeze retry must increment seed by +1 each attempt")
        self.assertEqual(len(set(widths)), 1, "Freeze retry must keep resolution unchanged (not step down OOM ladder)")
        self.assertEqual(len(set(prompts)), 1, "Director prompt must remain 100% verbatim across all retries")

    def test_f5_gate_dispute_quarantines_to_review_without_auto_retry_or_bypass(self):
        # Declared camera_move="dolly_in" receiving a pure 2D pan/zoom clip (mean_mad ~ 5.5 >= 0.15)
        # triggers REJECT_KEN_BURNS_PAN_ZOOM -> classified as GATE_DISPUTE -> saved to _review/gate_disputes/, 0 retries, ok=False!
        url, state = self._start_mock_comfy(mode="normal")
        kb_bytes = self.vids["kenburns"].read_bytes()
        probe = self._probe_16g(comfy=True)
        out_dir = self.work / "out_dispute"

        orig_urlopen = orchestrator.ComfyUIAdapter._render
        # Patch mock ComfyUI /view response via custom clip bytes by patching Path.write_bytes only for .mp4 download
        # Simpler: start a tiny mock or patch urllib in comfyui_adapter for /view
        from adapters import comfyui_adapter
        real_urlopen = comfyui_adapter.urllib.request.urlopen

        class _FakeResp:
            def __init__(self, data: bytes):
                self._data = data
            def read(self):
                return self._data
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def patched_urlopen(req_or_url, *args, **kwargs):
            u = req_or_url if isinstance(req_or_url, str) else req_or_url.full_url
            if "/view?" in u:
                return _FakeResp(kb_bytes)
            return real_urlopen(req_or_url, *args, **kwargs)

        plan = {
            "shots": [{
                "shot_id": "s_disp",
                "duration_s": 2.5,
                "aspect_ratio": "16:9",
                "camera_move": "dolly_in",
                "action": "Camera dollies in toward doorway",
                "seed": 55,
            }]
        }
        with mock.patch.object(comfyui_adapter.urllib.request, "urlopen", side_effect=patched_urlopen), \
             mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=probe):
            res = orchestrator.execute_production(
                plan=plan,
                base_dir=self.work,
                out_dir=out_dir,
                comfy_url=url,
                allow_blender_fallback=False,
                comfy_poll_s=0.02,
            )
        self.assertFalse(res["ok"], "Gate dispute must NOT silently bypass motion_gate")
        self.assertEqual(len(state["submits"]), 1, "Gate dispute must NOT auto-retry (0 retries = 1 total submit)")
        dispute_dir = out_dir / "_review" / "gate_disputes"
        self.assertTrue(list(dispute_dir.glob("*s_disp*.mp4")), "Disputed video must be saved in _review/gate_disputes/")
        self.assertTrue(list(dispute_dir.glob("*s_disp*.json")), "Disputed pixel metrics must be saved in _review/gate_disputes/")

    def test_f5_duplicate_request_fingerprint_is_intercepted_before_comfyui_submit(self):
        fp1 = orchestrator.compute_comfy_request_fingerprint(
            workflow="wan22_t2v_5b.workflow.json",
            model="wan2.2_ti2v_5B_fp16.safetensors",
            width=832, height=480, frames=49, steps=16, seed=77,
            prompt="hello rain", ref_files={}, base_dir=self.work,
        )
        fp2 = orchestrator.compute_comfy_request_fingerprint(
            workflow="wan22_t2v_5b.workflow.json",
            model="wan2.2_ti2v_5B_fp16.safetensors",
            width=832, height=480, frames=49, steps=16, seed=77,
            prompt="hello rain", ref_files={}, base_dir=self.work,
        )
        self.assertEqual(fp1, fp2)

        url, state = self._start_mock_comfy(mode="normal")
        probe = self._probe_16g(comfy=True)
        shot = {"shot_id": "s01", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Walk", "seed": 77}
        prompt_text, _ = orchestrator.shot_binding.compose_prompt(shot)
        # Pre-compute the exact fingerprint for step 1 (832x480, 24fps -> 49 frames, 16 steps, seed=77)
        blocked_fp = orchestrator.compute_comfy_request_fingerprint(
            workflow="wan22_t2v_5b.workflow.json",
            model="wan2.2_ti2v_5B_fp16.safetensors",
            width=832, height=480, frames=49, steps=16, seed=77,
            prompt=prompt_text, ref_files={}, base_dir=self.work,
        )
        out = orchestrator.render_shot_with_fallback(
            shot=shot,
            out_rel=Path("clips/s01.mp4"),
            base_dir=self.work,
            probe_report=probe,
            comfy_url=url,
            workflows_dir=ROOT / "assets/workflows",
            allow_blender_fallback=False,
            comfy_poll_s=0.02,
            prior_failed_fingerprints={blocked_fp},
        )
        self.assertFalse(out["ok"])
        self.assertEqual(len(state["submits"]), 0, "Matching prior failed fingerprint must intercept before ComfyUI submit")


class TakeoverRegressionTests(unittest.TestCase):
    def test_empty_loader_choices_reject_missing_vae(self):
        from adapters.comfyui_adapter import find_incompatible_workflow_models

        graph = {"1": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}}}
        live = {"VAELoader": {"input": {"required": {"vae_name": [[]]}}}}
        self.assertEqual(find_incompatible_workflow_models(graph, live), ["VAELoader:wan2.2_vae.safetensors"])

    def test_adapter_submits_adapted_loader_filename_after_history_timeout(self):
        from adapters import comfyui_adapter
        from adapters.base import ShotRequest

        wf_dir = ROOT / "assets/workflows"
        original = "wan2.2_ti2v_5B_fp16.safetensors"
        selected = f"video/{original}"
        graph = json.loads((wf_dir / "wan22_t2v_5b.workflow.json").read_bytes())
        live = {node["class_type"]: {} for node in graph.values()}
        live["UNETLoader"] = {"input": {"required": {"unet_name": [[selected]]}}}
        responses = [live, {"prompt_id": "pid"}, TimeoutError(),
                     {"pid": {"outputs": {"11": {"images": [{"filename": "shot.mp4"}]}}}}]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            adapter = comfyui_adapter.ComfyUIAdapter(
                base, workflow_path=wf_dir / "wan22_t2v_5b.workflow.json",
                schema_path=wf_dir / "wan22_t2v_5b.schema.json", poll_interval_s=0,
                override_params={"model_file": original},
            )
            req = ShotRequest(shot_id="s01", prompt="Bus moves", duration_s=2.0, aspect_ratio="16:9",
                              output_path=Path("shot.mp4"))
            with (mock.patch.object(comfyui_adapter, "_http_json", side_effect=responses) as http,
                  mock.patch.object(comfyui_adapter.urllib.request, "urlopen") as media):
                media.return_value.__enter__.return_value.read.return_value = b"response body"
                result = adapter._render(req, base / req.output_path)
            self.assertTrue(result.ok)
            self.assertEqual(result.model_version, selected)
            graph_sent = http.call_args_list[1].args[1]["prompt"]
            self.assertEqual(graph_sent["1"]["inputs"]["unet_name"], selected)

    def test_failed_audio_strip_blocks_native_audio_in_tts_shot(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            clip = base / "input.mp4"
            clip.touch()
            failure = subprocess.CompletedProcess([], 1, stderr=b"strip failed")
            with (mock.patch.object(audio_pipeline.shutil, "which", return_value="ffmpeg"),
                  mock.patch.object(orchestrator.assemble, "probe", return_value=({}, {}, {})),
                  mock.patch.object(audio_pipeline.subprocess, "run", return_value=failure)):
                with self.assertRaisesRegex(RuntimeError, "FFMPEG_FAILED.*s01"):
                    audio_pipeline.apply_clip_audio_policy([{"shot_id": "s01", "audio_source": "tts"}], [clip], base)

    def test_quality_tools_missing_do_not_trigger_seed_retry(self):
        self.assertEqual(orchestrator.classify_shot_failure(
            None, None, [{"code": "CONTENT_VERIFICATION_UNAVAILABLE"}], None, {"camera_move": "pan"},
        ), "ENV_OR_CONFIG_ERROR")
        self.assertEqual(orchestrator.classify_shot_failure(
            None, None, [{"code": "VIDEO_FILE_UNREADABLE"}], None, {"camera_move": "pan"},
        ), "EXECUTION_OTHER")

    def test_review_pack_does_not_substitute_missing_middle_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            clip = base / "shot.mp4"

            def frame(_clip, _stamp, output):
                if output.name == "frame_0001.png":
                    output.write_bytes(b"head frame placeholder")
                    return True
                return False

            with (mock.patch.object(motion_gate, "_probe_video_stream", return_value=({"duration_s": 2}, None)),
                  mock.patch.object(orchestrator, "_extract_frame_at", side_effect=frame),
                  mock.patch.object(orchestrator, "_extract_last_frame", return_value=False),
                  mock.patch.object(orchestrator.shutil, "which", return_value="ffmpeg"),
                  mock.patch.object(orchestrator.subprocess, "run") as tile):
                result = orchestrator._generate_review_pack(
                    [{"shot_id": "s01"}], [{"shot_id": "s01"}], [clip], [], base, base / "_review",
                )
            tile.assert_not_called()
            self.assertIsNone(result["continuity_strip"])
            self.assertFalse((base / "_runtime_review_frames/frame_0002.png").exists())


class DeliveryBundlePathTests(P0BaseCase):
    """The published bundle must pass the documented motion_gate.py command as it is, wherever it sits."""

    def _gate_cli(self, manifest_path):
        # Another working directory, so only the manifest's own folder can resolve the clips.
        r = subprocess.run(
            [sys.executable, str(shared.SCRIPTS / "core" / "motion_gate.py"),
             "--manifest", str(manifest_path), "--mode", "film"],
            cwd=self.media_dir, capture_output=True, text=True, encoding="utf-8",
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)["status"], "PASS")

    def test_published_bundle_passes_gate_in_place_from_cache_and_after_move(self):
        url, state = self._start_mock_comfy(mode="normal")
        plan = {"shots": [
            {"shot_id": "s01", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Hero stands"},
            {"shot_id": "s02", "duration_s": 2.0, "aspect_ratio": "16:9", "action": "Hero walks"},
        ]}
        out_dir = self.work / "out_bundle"

        def deliver():
            with mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=self._probe_16g()):
                res = orchestrator.execute_production(
                    plan=plan, base_dir=self.work, out_dir=out_dir, comfy_url=url,
                    allow_blender_fallback=False, comfy_poll_s=0.02, overwrite=True,
                )
            self.assertTrue(res["ok"], res)
            return self.work / res["files"]["delivery_manifest.json"], res["delivery"]["artifacts"]

        rendered, _ = deliver()
        submits = len(state["submits"])
        cached, artifacts = deliver()
        self.assertEqual(len(state["submits"]), submits, "the second delivery must come from approved clips")
        moved = self.work / "elsewhere" / "handed over"
        moved.parent.mkdir()
        shutil.copytree(cached.parent, moved)

        published = {Path(a["path"]).name: a["sha256"] for a in artifacts}
        for manifest_path in (rendered, cached, moved / "delivery_manifest.json"):
            if manifest_path.parent == moved:
                shutil.rmtree(out_dir)
            with self.subTest(bundle=manifest_path.parent.name):
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                self.assertEqual([s["shot_id"] for s in manifest["shots"]], ["s01", "s02"])
                self.assertTrue((manifest_path.parent / manifest["master_output"]).is_file())
                for shot in manifest["shots"]:
                    clip = manifest_path.parent / shot["output_path"]
                    self.assertTrue(clip.is_file(), shot["output_path"])
                    if manifest_path != rendered:
                        self.assertEqual(hashlib.sha256(clip.read_bytes()).hexdigest(), published[shot["output_path"]])
                self._gate_cli(manifest_path)


class F6DeliveryStatesContinuityStripAndQcTests(P0BaseCase):
    """F6: 3-tier QC record, high aesthetics never offset tech_gate==FAIL, 4-state delivery_manifest, continuity_strip.png & blank qc_review_template.json."""

    def test_f6_qc_score_preserves_minimums_and_blocks_high_aesthetics_from_offsetting_tech_fail(self):
        import qc_score
        plan = {"shots": [
            {"shot_id": "s01", "dialogue": "Hello", "sound_design": {"speech": "dialogue", "effects": "rain", "ambience": "wind", "music": "none"}},
            {"shot_id": "s02", "dialogue": "World", "sound_design": {"speech": "dialogue", "effects": "rain", "ambience": "wind", "music": "none"}},
        ]}
        # Blank review template -> TECH_PASSED_PENDING_HUMAN when tech_gate==PASS
        tpl = qc_score.review_template(plan, reference_paths_by_shot={"s01": ["refs/hero.png"]}, continuity_strip="_review/continuity_strip.png")
        rep_pending = qc_score.evaluate_delivery(tpl, shotlist=plan)
        self.assertEqual(rep_pending["delivery_status"], "TECH_PASSED_PENDING_HUMAN")
        self.assertEqual(rep_pending["tech_gate"], "PASS")
        self.assertEqual(rep_pending["semantic_review"], "SKIPPED_OFFLINE")
        self.assertEqual(rep_pending["artistic_eval"], "PENDING")

        # Fill all 10 dimensions with max score 5 on both shots, EXCEPT tech_gate == FAIL -> MUST remain TECH_FAILED!
        perfect_art = copy.deepcopy(tpl)
        for s in perfect_art["shots"]:
            s["scores"] = {d: 5 for d in qc_score.DIMENSIONS}
        perfect_art["tech_gate"] = "FAIL"
        perfect_art["artistic_eval"] = "APPROVED"
        rep_tech_fail = qc_score.evaluate_delivery(perfect_art, shotlist=plan)
        self.assertEqual(rep_tech_fail["delivery_status"], "TECH_FAILED", "High aesthetic scores must NEVER offset tech_gate == FAIL")
        self.assertFalse(rep_tech_fail["passed"])

        # CLI exit code must also be 1 when tech_gate == FAIL even with all 5s
        scores_file = self.work / "tech_fail_scores.json"
        scores_file.write_text(json.dumps(perfect_art), encoding="utf-8")
        r_cli = subprocess.run([sys.executable, str(SCRIPTS / "qc_score.py"), str(scores_file)], capture_output=True, text=True)
        self.assertEqual(r_cli.returncode, 1)

        # Single shot failing per-shot minimum when tech_gate == PASS -> REVISE_REQUIRED (existing qc_score logic preserved)
        one_low = copy.deepcopy(perfect_art)
        one_low["tech_gate"] = "PASS"
        one_low["shots"][1]["scores"]["identity_consistency"] = 3  # minimum is 4
        rep_revise = qc_score.evaluate_delivery(one_low, shotlist=plan)
        self.assertEqual(rep_revise["delivery_status"], "REVISE_REQUIRED")
        self.assertEqual(rep_revise["failed_shots"], ["s02"])

        # Both shots pass all minimums & weighted mean >= 4.5 AND tech_gate == PASS -> ACCEPTED
        all_good = copy.deepcopy(perfect_art)
        all_good["tech_gate"] = "PASS"
        rep_acc = qc_score.evaluate_delivery(all_good, shotlist=plan)
        self.assertEqual(rep_acc["delivery_status"], "ACCEPTED")
        self.assertTrue(rep_acc["passed"])

    def test_f6_render_outputs_pending_human_manifest_continuity_strip_and_blank_qc_template(self):
        url, _state = self._start_mock_comfy(mode="normal")
        probe = self._probe_16g(comfy=True)
        ref_dir = self.work / "refs"
        ref_dir.mkdir(exist_ok=True)
        shutil.copyfile(self.media_dir / "plate.png", ref_dir / "hero_ref.png")

        plan = {
            "shots": [
                {"shot_id": "s01", "duration_s": 2.0, "aspect_ratio": "16:9", "start_frame": "refs/hero_ref.png", "action": "Hero stands"},
                {"shot_id": "s02", "duration_s": 2.0, "aspect_ratio": "16:9", "chain_from": "s01", "action": "Hero walks"},
            ]
        }
        out_dir = self.work / "out_f6"
        with mock.patch.object(orchestrator.probe_env, "probe_environment", return_value=probe):
            res = orchestrator.execute_production(
                plan=plan,
                base_dir=self.work,
                out_dir=out_dir,
                comfy_url=url,
                allow_blender_fallback=False,
                comfy_poll_s=0.02,
            )
        self.assertTrue(res["ok"], res)
        manifest_path = self.work / res["files"]["delivery_manifest.json"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        # 1) delivery_manifest.json status MUST be TECH_PASSED_PENDING_HUMAN (one of the 4 allowed statuses, never ACCEPTED)
        allowed_statuses = {"TECH_FAILED", "TECH_PASSED_PENDING_HUMAN", "ACCEPTED", "REVISE_REQUIRED"}
        self.assertIn(manifest.get("status"), allowed_statuses)
        self.assertEqual(manifest.get("status"), "TECH_PASSED_PENDING_HUMAN")
        self.assertEqual(manifest.get("delivery_status"), "TECH_PASSED_PENDING_HUMAN")
        self.assertEqual(manifest.get("tech_gate"), "PASS")
        self.assertEqual(manifest.get("semantic_review"), "SKIPPED_OFFLINE")
        self.assertEqual(manifest.get("artistic_eval"), "PENDING")

        # 2) out_dir/_review/continuity_strip.png exists and is a valid tiled PNG image (3 columns x 2 rows)
        strip_path = out_dir / "_review" / "continuity_strip.png"
        self.assertTrue(strip_path.is_file(), "continuity_strip.png must be generated in out_dir/_review/")
        self.assertEqual(strip_path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        probe_out = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(strip_path),
        ], text=True))
        w = probe_out["streams"][0]["width"]
        h = probe_out["streams"][0]["height"]
        self.assertGreaterEqual(w, 320 * 3)
        self.assertGreaterEqual(h, 180 * 2)

        # 3) out_dir/_review/qc_review_template.json exists, has blind 3 questions, reference paths annotated, and ALL artistic scores None!
        tpl_path = out_dir / "_review" / "qc_review_template.json"
        self.assertTrue(tpl_path.is_file(), "qc_review_template.json must be generated in out_dir/_review/")
        tpl_data = json.loads(tpl_path.read_text(encoding="utf-8"))
        self.assertEqual(tpl_data.get("delivery_status"), "TECH_PASSED_PENDING_HUMAN")
        self.assertEqual(tpl_data.get("artistic_eval"), "PENDING")
        self.assertEqual(tpl_data.get("semantic_review"), "SKIPPED_OFFLINE")
        prompts_blob = json.dumps(tpl_data.get("blind_review_prompts") or {}, ensure_ascii=False)
        for q_kw in ("角色想什麼", "何時轉折", "何處出戲"):
            self.assertIn(q_kw, prompts_blob)
        self.assertIn("refs/hero_ref.png", json.dumps(tpl_data["shots"][0].get("reference_paths") or []))
        for s_row in tpl_data["shots"]:
            for dim, val in s_row["scores"].items():
                self.assertIsNone(val, f"Program must NEVER auto-fill artistic score {dim}: got {val}")






if __name__ == "__main__":
    unittest.main()
