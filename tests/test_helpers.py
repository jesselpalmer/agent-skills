"""Check the skills' helper scripts as people get them: linked, copied, zipped or in the plugin."""

import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
INSTALL = runpy.run_path(str(ROOT / "install.py"))
SHIPPED = shutil.ignore_patterns("__pycache__", ".score_cache")


class Helpers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def works(self, skills):
        """Run every helper from a skills folder, away from this checkout."""
        for name, helpers in INSTALL["HELPERS"].items():
            for helper in helpers:
                script = skills / name / "scripts" / helper
                command = [sys.executable, "-I", "-B", str(script), "--help"]
                done = subprocess.run(command, cwd=self.tmp, capture_output=True, text=True, check=False)
                self.assertEqual(done.returncode, 0, f"{script}\n{done.stderr}")

    def test_the_lists_of_helpers_are_current(self):
        sums = runpy.run_path(str(ROOT / "scripts/update_checksums.py"))["sums"]
        folders = {path.parent.name: path for path in SKILLS.glob("*/scripts")}
        self.assertEqual(set(folders), set(INSTALL["HELPERS"]))
        for name, folder in folders.items():
            with self.subTest(skill=name):
                scripts = sorted(path.name for path in folder.iterdir() if path.name != "__pycache__")
                self.assertEqual(scripts, sorted(["SHA256SUMS", *INSTALL["HELPERS"][name]]))
                message = "Review the change, then run python3 scripts/update_checksums.py"
                self.assertEqual((folder / "SHA256SUMS").read_text(encoding="utf-8"), sums(folder), message)
                text = (folder.parent / "SKILL.md").read_text(encoding="utf-8")
                for helper in INSTALL["HELPERS"][name]:
                    self.assertIn(f"(scripts/{helper})", text)

    def test_a_linked_install(self):
        done = subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"), "--no-detect", "deliver"],
            env={**os.environ, "HOME": str(self.tmp)},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.works(self.tmp / ".agents/skills")

    def test_a_copied_install(self):
        for name in ("deliver", "prune", "panel"):
            shutil.copytree(SKILLS / name, self.tmp / "skills" / name, ignore=SHIPPED)
        self.works(self.tmp / "skills")

    def test_the_plugin(self):
        manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["name"])
        plugin = self.tmp / "plugin"
        shutil.copytree(ROOT / ".claude-plugin", plugin / ".claude-plugin")
        shutil.copytree(SKILLS, plugin / "skills", ignore=SHIPPED)
        self.works(plugin / "skills")

    @unittest.skipUnless(shutil.which("zip"), "zip is not installed")
    def test_the_zip_files(self):
        # The script empties dist/, so it runs in a copy.
        copy = self.tmp / "copy"
        shutil.copytree(SKILLS, copy / "skills", ignore=SHIPPED)
        shutil.copytree(ROOT / "scripts", copy / "scripts", ignore=SHIPPED)
        subprocess.run([str(copy / "scripts/zip_skills.sh")], check=True, capture_output=True)
        for name in INSTALL["HELPERS"]:
            with zipfile.ZipFile(copy / "dist" / f"{name}.zip") as archive:
                archive.extractall(self.tmp / "unzipped")
        self.works(self.tmp / "unzipped")


if __name__ == "__main__":
    unittest.main()
