#!/usr/bin/env python3
"""Tests for onyx-discframe scripts. Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import validate_shotlist  # noqa: E402
import init_project  # noqa: E402


def load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return json.load(fh)


class TestValidate(unittest.TestCase):
    def test_valid_example_passes(self):
        errors, warnings = validate_shotlist.validate(
            load("assets/templates/shotlist.example.json"))
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_invalid_fixture_catches_all_classes(self):
        errors, _ = validate_shotlist.validate(
            load("tests/fixtures/shotlist.invalid.json"))
        codes = {e["code"] for e in errors}
        for expected in ("SPACE_FUSION", "AXIS_CROSS", "DIRECTION_FLIP",
                         "ENTRY_EXIT_MISMATCH", "TELEPORT", "IDENTITY_DRIFT",
                         "DURATION", "SPACE_CHANGE_WITHOUT_ESTABLISHING"):
            self.assertIn(expected, codes)

    def test_retry_cap_and_budget(self):
        data = load("tests/fixtures/shotlist.valid.json")
        data["project"]["max_retries_per_shot"] = 9
        data["project"]["budget_ceiling"] = 1
        codes = {e["code"] for e in validate_shotlist.validate(data)[0]}
        self.assertIn("RETRY_LIMIT", codes)
        self.assertIn("BUDGET_EXCEEDED", codes)

    def test_cli_exit_codes(self):
        ok = subprocess.run([sys.executable, os.path.join(ROOT, "scripts/validate_shotlist.py"),
                             os.path.join(ROOT, "tests/fixtures/shotlist.valid.json")],
                            capture_output=True, text=True)
        bad = subprocess.run([sys.executable, os.path.join(ROOT, "scripts/validate_shotlist.py"),
                              os.path.join(ROOT, "tests/fixtures/shotlist.invalid.json")],
                             capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0)
        self.assertEqual(bad.returncode, 1)


class TestInitProject(unittest.TestCase):
    def test_create_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, state, created = init_project.init_project("demo", tmp, budget=50)
            self.assertTrue(created)
            for name in ("project.json", "state.json", "shotlist.json",
                         "DECISIONS.md", "QC_LOG.md"):
                self.assertTrue(os.path.exists(os.path.join(root, name)), name)
            root2, state2, created2 = init_project.init_project("demo", tmp)
            self.assertFalse(created2)
            self.assertEqual(root, root2)


class TestAssembleDryRun(unittest.TestCase):
    def test_dry_run(self):
        manifest = os.path.join(ROOT, "assets/templates/manifest.example.json")
        result = subprocess.run([sys.executable, os.path.join(ROOT, "scripts/assemble.py"),
                                 "--manifest", manifest, "--dry-run"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("ffmpeg", result.stdout)


if __name__ == "__main__":
    unittest.main()
