"""Scene decision card: contract, references, and separation from rendering."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_scene import check_scene  # noqa: E402

CARD = json.loads((ROOT / "examples/rainy_last_bus.scene.json").read_text(encoding="utf-8"))
PLAN = json.loads((ROOT / "examples/rainy_last_bus.json").read_text(encoding="utf-8"))


class SceneDecisionTests(unittest.TestCase):
    def codes(self, change=None):
        card = deepcopy(CARD)
        if change:
            change(card)
        errors, warnings = check_scene(card, PLAN)
        return {e["code"] for e in errors}, {w["code"] for w in warnings}

    def test_bundled_card_is_clean(self):
        self.assertEqual(self.codes(), (set(), set()))

    def test_errors(self):
        observed = {"shot_id": "s03", "state": "observed", "time_source": "measured", "in_s": 0, "out_s": 2}
        cases = {
            "UNKNOWN_CONTRACT": lambda c: c.update(contract_version="2.0"),
            "BAD_CARD": lambda c: c.update(command="echo"),
            "UNKNOWN_SHOT": lambda c: c["must_events"][0]["shot_ids"].append("s99"),
            "UNDECIDED_SHOT": lambda c: c["must_events"][0]["shot_ids"].append("s07"),
            "DUPLICATE_SHOT": lambda c: c["shots"].append(deepcopy(c["shots"][0])),
            "EVENT_LOST": lambda c: c["shots"][4].update(delete_test="drop"),
            "NO_ALTERNATIVE": lambda c: c["montage"].update(rejected=[{"method": "narrative", "why_not": "x"}]),
            "BAD_RANGE": lambda c: c["edit_plan"][0].update(in_s=3),
            "NO_SOURCE": lambda c: c.update(edit_plan=[observed]),
            "BAD_TIME_SOURCE": lambda c: c["edit_plan"][0].update(time_source="measured"),
            "PLANNED_WITH_SOURCE": lambda c: c["edit_plan"][0].update(source_sha256="0" * 64),
            "UNPROVEN_PASS": lambda c: c.update(review={"status": "PASS"}),
        }
        for code, change in cases.items():
            with self.subTest(code=code):
                self.assertIn(code, self.codes(change)[0])

    def test_an_event_needs_every_shot_it_lists(self):
        # s03 is the only shot that shows the time left; s02 of the same event stays.
        self.assertEqual(self.codes(lambda c: c["shots"][2].update(delete_test="drop"))[0], {"EVENT_LOST"})
        self.assertEqual(self.codes(lambda c: c["shots"][2].update(delete_test="merge"))[0], set())

    def test_boilerplate_is_reported(self):
        def same(card):
            for shot in card["shots"]:
                shot["cut_on"] = "The action ends."
        self.assertEqual(self.codes(same), (set(), {"BOILERPLATE"}))

    def test_cli_exit_codes(self):
        script = str(ROOT / "scripts/check_scene.py")
        plan = str(ROOT / "examples/rainy_last_bus.json")
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{", encoding="utf-8")
            for card, status in ((ROOT / "examples/rainy_last_bus.scene.json", 0), (Path(plan), 1), (bad, 2)):
                run = subprocess.run([sys.executable, script, str(card), "--shotlist", plan], capture_output=True)
                self.assertEqual(run.returncode, status, run.stderr)

    def test_rendering_code_never_reads_cards(self):
        for path in (ROOT / "scripts").rglob("*.py"):
            if path.name != "check_scene.py":
                self.assertNotIn("scene-decision", path.read_text(encoding="utf-8"), path)

    def test_skill_stays_small_and_links_resolve(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertLess(len(skill.encode("utf-8")), 18000)
        self.assertLess(len(skill.splitlines()), 300)
        for ref in (ROOT / "references").glob("*.md"):
            self.assertIn(f"references/{ref.name}", skill)


if __name__ == "__main__":
    unittest.main()
