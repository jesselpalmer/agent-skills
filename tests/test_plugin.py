"""Check the plugin manifests that publish every skill as one codepail plugin.

The single plugin that .claude-plugin/marketplace.json lists is the repository root, so the
plugin's skills are the skills folder itself, and the repository needs no second copy of them.
These tests check the manifests' structure. Installing and running the plugin is checked by
hand, as the README's Compatibility section records.
"""

import json
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
NAME = "codepail"
REPOSITORY = "https://github.com/jesselpalmer/codepail"
OLD_REPOSITORY = "jesselpalmer/agent-skills"
ICON = ROOT / ".claude-plugin" / "icon.png"
BRAND_ICON = ROOT / "brand" / "png" / "codepail-icon-1024.png"
SKIP_FOLDERS = {".git", ".venv", ".ruff_cache", "__pycache__", "node_modules"}


def load(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def repository_files():
    """Return the files Git tracks, so local worktrees and untracked files are not scanned."""
    try:
        command = ["git", "ls-files", "-z"]
        listed = subprocess.run(command, cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
    except (OSError, subprocess.CalledProcessError):
        # Not a Git checkout, such as an unpacked archive: scan the folder instead.
        files = []
        for folder, folders, names in os.walk(ROOT):
            folders[:] = [name for name in folders if name not in SKIP_FOLDERS]
            files.extend(Path(folder, name) for name in names)
        return files
    return [ROOT / name for name in listed.split("\0") if name]


class PluginManifestTests(unittest.TestCase):
    def test_plugin_is_named_for_the_project(self):
        # The plugin name is visible to users: Claude Code namespaces plugin skills by it,
        # as in /codepail:ci.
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

    def test_plugin_icon_is_a_1024_px_square_png(self):
        # Plugin listings show the icon in a square, and the brand exports it at 1024 px.
        icon = ICON.read_bytes()
        self.assertEqual(icon[:8], b"\x89PNG\r\n\x1a\n")
        width = int.from_bytes(icon[16:20], "big")
        height = int.from_bytes(icon[20:24], "big")
        self.assertEqual((width, height), (1024, 1024))

    def test_plugin_icon_matches_the_brand_icon(self):
        if not BRAND_ICON.exists():
            self.skipTest(f"{BRAND_ICON.relative_to(ROOT)} is not in this checkout")
        self.assertEqual(ICON.read_bytes(), BRAND_ICON.read_bytes(), "Copy the brand icon to .claude-plugin/icon.png")

    def test_readme_clones_the_plugin_repository(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        clones = re.findall(r"git clone (\S+)", readme)
        self.assertEqual(clones, [f"{REPOSITORY}.git"])

    def test_old_repository_name_appears_only_in_the_rename_note(self):
        # The repository was called jesselpalmer/agent-skills. GitHub redirects that address,
        # but new links should use the current one. Only the README's upgrade note names it.
        found = {}
        for path in repository_files():
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if path.resolve() != Path(__file__).resolve() and OLD_REPOSITORY in text:
                found[path.relative_to(ROOT).as_posix()] = text.count(OLD_REPOSITORY)
        self.assertEqual(found, {"README.md": 1})


if __name__ == "__main__":
    unittest.main()
