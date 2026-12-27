"""Release gate for workflows: pinned actions, read-only permissions, nothing reported outside."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def test_actions_are_pinned_and_read_only(self):
        flows = sorted((ROOT / ".github/workflows").glob("*.y*ml"))
        self.assertTrue(flows)
        for flow in flows:
            text = flow.read_text(encoding="utf-8")
            uses = re.findall(r"uses:\s*(\S+)([^\n]*)", text)
            for ref, comment in uses:
                self.assertRegex(ref, r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$", flow.name)
                self.assertRegex(comment, r"# v\d+\.\d+\.\d+", flow.name)
            self.assertRegex(text, r"(?m)^permissions:\n  contents: read$")
            self.assertNotRegex(text, r":\s*write\b|write-all|pull_request_target")
            self.assertEqual(text.count("actions/checkout@"), text.count("persist-credentials: false"))
            for switch in ("report_to_hol", "online", "submission_enabled", "upload_sarif"):
                self.assertNotRegex(text, switch + r""":\s*["']?true""")

    def test_actions_get_weekly_update_checks(self):
        text = (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
        self.assertIn("package-ecosystem: github-actions\n", text)
        self.assertIn("interval: weekly\n", text)

    def test_scanner_gate_uses_install_folder_name(self):
        flow = (ROOT / ".github/workflows/hol-plugin-scanner.yml").read_text(encoding="utf-8")
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        name = re.search(r"(?m)^name:\s*(\S+)$", skill).group(1)
        gate, record = flow.split("  catalog-view:\n")
        self.assertIn(f"path: {name}\n", gate)
        self.assertIn("plugin_dir: ${{ github.workspace }}/" + name + "\n", gate)
        self.assertGreaterEqual(int(re.search(r"min_score: (\d+)", gate).group(1)), 95)
        self.assertRegex(gate, r"fail_on_severity: (high|medium|low|info)\b")
        self.assertNotIn("min_score", record)
        self.assertNotIn("continue-on-error", flow)


if __name__ == "__main__":
    unittest.main()
