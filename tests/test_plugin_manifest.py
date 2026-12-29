"""The plugin manifest must stay true: same version, same skill, real files."""
from pathlib import Path
import json
import re
import struct
import unittest

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/DJAndy0102/ONYX-DiscFrame"


def front_matter(path):
    text = path.read_text(encoding="utf-8")
    block = re.match(r"---\n(.*?)\n---\n", text, re.S).group(1)
    return dict(re.findall(r"(?m)^\s*([a-z]+): (.+)$", block))


class PluginManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        self.interface = self.manifest["interface"]
        self.skill = front_matter(ROOT / "SKILL.md")

    def inside(self, value):
        self.assertTrue(value.startswith("./"), value)
        path = (ROOT / value).resolve()
        self.assertTrue(path.is_relative_to(ROOT), value)
        return path

    def test_identity_matches_the_skill(self):
        self.assertEqual(self.manifest["name"], self.skill["name"])
        self.assertEqual("V" + self.manifest["version"], self.skill["version"].strip('"'))
        self.assertEqual(self.manifest["license"], self.skill["license"])
        self.assertEqual(self.manifest["author"]["name"], self.skill["author"])
        self.assertEqual(self.manifest["repository"], REPOSITORY)

    def test_only_one_skill_entry_and_it_leads_to_the_root_skill(self):
        # Codex ignores "./" as a skills path. A visible folder such as ./skills/
        # would list the skill twice for people who copy the whole repository.
        folder = self.inside(self.manifest["skills"])
        self.assertTrue(folder.relative_to(ROOT).parts[0].startswith("."))
        entries = sorted(folder.rglob("SKILL.md"))
        self.assertEqual(entries, [folder / self.skill["name"] / "SKILL.md"])
        entry = front_matter(entries[0])
        for key in ("name", "description", "license", "compatibility"):
            self.assertEqual(entry[key], self.skill[key], key)
        target = re.search(r"`((?:\.\./)+SKILL\.md)`", entries[0].read_text(encoding="utf-8")).group(1)
        self.assertEqual((entries[0].parent / target).resolve(), ROOT / "SKILL.md")
        visible = [p for p in ROOT.rglob("SKILL.md") if not any(part.startswith(".") for part in p.relative_to(ROOT).parts)]
        self.assertEqual(visible, [ROOT / "SKILL.md"])

    def test_images_exist_and_are_real_png_files(self):
        for value in [self.interface["composerIcon"], self.interface["logo"], *self.interface["screenshots"]]:
            data = self.inside(value).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", value)
            width, height = struct.unpack(">II", data[16:24])
            self.assertGreaterEqual(min(width, height), 400, value)
            self.assertLess(len(data), 300_000, value)

    def test_links_point_at_this_repository(self):
        links = {k: v for k, v in self.interface.items() if k.endswith("URL")}
        for key in ("homepage", "documentationUrl"):
            links[key] = self.manifest[key]
        for key, link in links.items():
            self.assertTrue(link.startswith(REPOSITORY), key)
            page = re.fullmatch(re.escape(REPOSITORY) + r"/blob/main/(.+)", link)
            if page:
                self.assertTrue((ROOT / page.group(1)).is_file(), link)

    def test_user_guide_links_and_pictures_exist(self):
        guide = ROOT / "docs/user-guide.md"
        text = guide.read_text(encoding="utf-8")
        self.assertEqual(self.manifest["documentationUrl"], f"{REPOSITORY}/blob/main/docs/user-guide.md")
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
            if not target.startswith("https://"):
                self.assertTrue((guide.parent / target).resolve().is_file(), target)

    def test_listing_text_fits_codex_limits_and_names_what_is_not_included(self):
        prompts = self.interface["defaultPrompt"]
        self.assertLessEqual(len(prompts), 3)
        self.assertLessEqual(max(map(len, prompts)), 128)
        self.assertIn("does not include a video model", self.interface["longDescription"])

    def test_marketplace_offers_this_plugin(self):
        market = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual([p["name"] for p in market["plugins"]], [self.manifest["name"]])
        source = market["plugins"][0]["source"]
        self.assertEqual(source["source"], "local")
        self.assertEqual((ROOT / source["path"]).resolve(), ROOT)


if __name__ == "__main__":
    unittest.main()
