"""Check the plugin manifests that let Claude Code and Codex install every skill as one plugin.

Both agents read .claude-plugin/marketplace.json. The single plugin it lists is the
repository root, so the plugin's skills are the skills folder itself and stay in step
with the installer and the skills CLI without a second copy.
"""

import json
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
NAME = "codepail"
REPOSITORY = "https://github.com/jesselpalmer/codepail"
OLD_REPOSITORY = "jesselpalmer/agent-skills"


def load(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


class PluginManifestTests(unittest.TestCase):
    def test_plugin_is_named_for_the_project(self):
        # Claude Code shows each skill as <plugin name>:<skill name>, such as codepail:ci.
        plugin = load(PLUGIN)
        self.assertEqual(plugin["name"], NAME)
        self.assertEqual(plugin["repository"], REPOSITORY)

    def test_plugin_loads_the_default_skills_folder(self):
        plugin = load(PLUGIN)
        # A skills key would add folders to the default skills/ scan, and a version would hold
        # users on that version until someone remembers to bump it. Without one, updates follow
        # the repository's commits.
        self.assertNotIn("skills", plugin)
        self.assertNotIn("version", plugin)

    def test_marketplace_lists_the_repository_root_as_the_plugin(self):
        marketplace = load(MARKETPLACE)
        self.assertEqual(marketplace["name"], NAME)
        self.assertTrue(marketplace["owner"]["name"])
        entries = marketplace["plugins"]
        self.assertEqual([entry["name"] for entry in entries], [NAME])
        self.assertEqual(entries[0]["source"], "./")
        self.assertNotIn("version", entries[0])

    def test_plugin_icon_matches_the_brand_icon(self):
        # Claude Code finds the listing icon at .claude-plugin/icon.png. It copies the brand icon,
        # which lives under brand/ once the brand assets are in this checkout.
        icon = (ROOT / ".claude-plugin" / "icon.png").read_bytes()
        self.assertEqual(icon[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(int.from_bytes(icon[16:20], "big"), int.from_bytes(icon[20:24], "big"))
        brand = ROOT / "brand" / "png" / "codepail-icon-1024.png"
        if brand.exists():
            self.assertEqual(icon, brand.read_bytes(), "Copy the brand icon to .claude-plugin/icon.png")

    def test_readme_clones_the_plugin_repository(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        clones = re.findall(r"git clone (\S+)", readme)
        self.assertEqual(clones, [f"{REPOSITORY}.git"])

    def test_old_repository_name_appears_only_in_the_rename_note(self):
        # The repository was called jesselpalmer/agent-skills. GitHub redirects that address,
        # but new links should use the current one. Only the README's upgrade note names it.
        skip = {".git", ".venv", ".ruff_cache", "__pycache__", "node_modules"}
        found = {}
        for folder, folders, files in os.walk(ROOT):
            folders[:] = [name for name in folders if name not in skip]
            for name in files:
                path = Path(folder, name)
                try:
                    text = path.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                if path != Path(__file__).resolve() and OLD_REPOSITORY in text:
                    found[str(path.relative_to(ROOT))] = text.count(OLD_REPOSITORY)
        self.assertEqual(found, {"README.md": 1})


if __name__ == "__main__":
    unittest.main()
