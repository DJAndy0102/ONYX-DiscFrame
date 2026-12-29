"""Release gate for workflows: pinned actions, read-only permissions, exact names."""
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
        # Two gates: the repository as a plugin, and the plain skill without the manifest.
        self.assertIn("rm -r " + name + "/.codex-plugin " + name + "/.agents\n", gate)
        scores = [int(n) for n in re.findall(r"min_score: (\d+)", gate)]
        self.assertEqual(len(scores), 2)
        self.assertGreaterEqual(min(scores), 95)
        self.assertEqual(len(re.findall(r"fail_on_severity: (?:high|medium|low|info)\b", gate)), 2)
        self.assertNotIn("min_score", record)
        self.assertNotIn("continue-on-error", flow)


class NamingTests(unittest.TestCase):
    def test_names_and_references_survive_case_sensitive_systems(self):
        skip = {".git", "__pycache__"}
        paths = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if not skip & set(p.relative_to(ROOT).parts)}
        self.assertEqual(len(paths), len({p.lower() for p in paths}))
        self.assertIn("SKILL.md", paths)
        actual = {p.lower(): p for p in paths}
        checked = 0
        for doc in sorted(p for p in paths if p.endswith(".md")):
            text = (ROOT / doc).read_text(encoding="utf-8")
            for ref in re.findall(r"(?<![\w/.:-])((?:[\w.-]+/)+[\w.-]+\.(?:md|json|py|html|yml|gif|svg))(?!\w)", text):
                if ref.lower() in actual:
                    checked += 1
                    self.assertEqual(ref, actual[ref.lower()], doc)
        self.assertGreater(checked, 50)


if __name__ == "__main__":
    unittest.main()
