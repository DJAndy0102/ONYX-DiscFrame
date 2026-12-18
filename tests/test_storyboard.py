#!/usr/bin/env python3
"""current tests: timed beats, asset binding, sound design, extension chain,
aspect consistency, ledger domains, quantitative QC scoring.
Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import validate_shotlist  # noqa: E402
import qc_score  # noqa: E402


def load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return json.load(fh)


class TestExtendedValidation(unittest.TestCase):
    def test_extended_valid_fixture_passes(self):
        errors, warnings = validate_shotlist.validate(
            load("tests/fixtures/shotlist.extended.valid.json"))
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_upgraded_example_passes(self):
        errors, warnings = validate_shotlist.validate(
            load("assets/templates/shotlist.example.json"))
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_extended_invalid_catches_new_classes(self):
        errors, warnings = validate_shotlist.validate(
            load("tests/fixtures/shotlist.extended.invalid.json"))
        codes = {e["code"] for e in errors}
        for expected in ("BEAT_OVERLAP", "BEAT_BEYOND_SHOT", "REF_UNBOUND",
                         "SOUND_UNSPECIFIED", "ASPECT_CHANGE", "SOUND_CONFLICT",
                         "LEDGER_DOMAIN"):
            self.assertIn(expected, codes)
        warn_codes = {w["code"] for w in warnings}
        self.assertIn("EXTENSION_CHAIN_LONG", warn_codes)
        self.assertIn("BEAT_TOO_LONG", warn_codes)

    def test_registry_and_ledger_templates_parse(self):
        registry = load("assets/templates/asset-registry.example.json")
        ids = [a["asset_id"] for a in registry["assets"]]
        self.assertEqual(len(ids), len(set(ids)))
        ledger = load("assets/templates/continuity-ledger.example.json")
        self.assertTrue(set(ledger) <= validate_shotlist.LEDGER_DOMAINS)


class TestQcScore(unittest.TestCase):
    def _scores(self, **overrides):
        scores = {d: 5 for d in qc_score.DIMENSIONS}
        scores.update(overrides)
        return {"shots": [{"shot_id": "s01", "scores": scores}]}

    def test_all_max_passes(self):
        _, failures = qc_score.evaluate(self._scores())
        self.assertEqual(failures, [])

    def test_hard_fail_dimension_rejects(self):
        results, failures = qc_score.evaluate(self._scores(space_fusion_free=4))
        self.assertEqual(failures, ["s01"])
        self.assertTrue(any("HARD FAIL" in p for p in results[0]["problems"]))

    def test_below_minimum_and_weighted_mean(self):
        _, failures = qc_score.evaluate(
            self._scores(identity_consistency=3, prompt_adherence=3,
                         aesthetic_quality=2, motion_smoothness=2))
        self.assertEqual(failures, ["s01"])

    def test_template_and_cli(self):
        sheet = qc_score.template(load("tests/fixtures/shotlist.extended.valid.json"))
        self.assertEqual(len(sheet["shots"]), 3)
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as fh:
            json.dump(self._scores(), fh)
            path = fh.name
        try:
            result = subprocess.run(
                [sys.executable, os.path.join(ROOT, "scripts/qc_score.py"), path],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertIn("1/1 shot(s) pass", result.stdout)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
