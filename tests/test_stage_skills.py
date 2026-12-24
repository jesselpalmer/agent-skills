"""Check the copies that scripts/stage_skills.py makes, in throwaway repositories."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import stage_skills

import install


@unittest.skipUnless((ROOT / ".git").exists(), "copies come from a commit, and this is no Git checkout")
class StageSkills(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve() / "app"
        self.project.mkdir()
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.skills = self.project / ".claude" / "skills"

    def stage(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = stage_skills.main([str(self.project), *args])
        return code, out.getvalue()

    def folders(self):
        return sorted(path.name for path in self.skills.iterdir() if path.is_dir())

    def snapshot(self):
        return {
            path: path.read_bytes() for path in self.project.rglob("*") if path.is_file() and ".git" not in path.parts
        }

    def test_a_preview_changes_nothing(self):
        code, text = self.stage("coverage")
        self.assertEqual(code, 0)
        self.assertIn("add    coverage/SKILL.md", text)
        self.assertFalse((self.project / ".claude").exists())

    def test_a_skill_comes_with_what_it_depends_on(self):
        self.assertEqual(self.stage("coverage", "--apply")[0], 0)
        self.assertEqual(self.folders(), sorted(install.installation_order(["coverage"])))
        for name in ("prune", "deliver"):
            for helper in install.HELPERS[name]:
                self.assertTrue((self.skills / name / "scripts" / helper).is_file())
            done = subprocess.run(
                [sys.executable, "-B", self.skills / name / "scripts" / install.HELPERS[name][0], "--help"],
                cwd=self.project,
                capture_output=True,
                check=False,
            )
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_every_skill_and_a_second_run(self):
        self.stage("--apply")
        self.assertEqual(self.folders(), sorted(install.REQUIRES))
        before = self.snapshot()
        self.assertIn("up to date", self.stage("--apply")[1])
        self.assertEqual(self.snapshot(), before)

    def test_a_refresh_replaces_only_its_own_unchanged_files(self):
        self.stage("ready", "prune", "--apply")
        manifest = self.skills / stage_skills.MANIFEST
        kept = json.loads(manifest.read_text())
        # As if an older commit had been copied: other text in one file, and a file that is gone since.
        for name in ("ready/SKILL.md", "ready/old.md"):
            (self.skills / name).write_text("old\n")
            kept["files"][name] = stage_skills.digest(b"old\n")
        manifest.write_text(json.dumps(kept))
        code, text = self.stage("ready", "--apply")
        self.assertEqual(code, 0, text)
        self.assertIn("update ready/SKILL.md", text)
        self.assertIn("remove ready/old.md", text)
        self.assertEqual(self.folders(), ["ready"], "prune is no longer asked for")
        self.assertEqual(
            (self.skills / "ready/SKILL.md").read_bytes(), stage_skills.git("show", "HEAD:skills/ready/SKILL.md")
        )

    def test_other_files_are_never_touched(self):
        for case, path in (("their own skill", "ci/SKILL.md"), ("an edited copy", "ready/SKILL.md")):
            with self.subTest(case=case):
                self.stage("ready", "--apply")
                (self.skills / path).parent.mkdir(exist_ok=True)
                (self.skills / path).write_text("mine\n")
                before = self.snapshot()
                for args in ((), ("--remove",)) if path.startswith("ready") else ((),):
                    code, text = self.stage(*args, "--apply")
                    self.assertEqual(code, 1, text)
                    self.assertIn("nothing was changed", text)
                    self.assertEqual(self.snapshot(), before)

    def test_removal_leaves_everything_else(self):
        self.stage("--apply")
        mine = self.skills / "mine" / "SKILL.md"
        mine.parent.mkdir()
        mine.write_text("mine\n")
        extra = self.skills / "ready" / "notes.md"
        extra.write_text("my notes\n")
        self.assertIn("Preview only", self.stage("--remove")[1])
        self.assertIn("ready", self.folders())
        self.assertEqual(self.stage("--remove", "--apply")[0], 0)
        self.assertEqual(sorted(self.snapshot()), [mine, extra])
        self.assertIn("No copies", self.stage("--remove")[1])

    def test_links_and_strange_manifests_are_refused(self):
        elsewhere = self.project.parent / "elsewhere"
        elsewhere.mkdir()
        (self.project / ".claude").mkdir()
        self.skills.symlink_to(elsewhere)
        self.assertEqual(self.stage("ready", "--apply")[0], 1)
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.skills.unlink()
        self.skills.mkdir()
        (self.skills / stage_skills.MANIFEST).write_text(json.dumps({"files": {"../../README.md": "x"}}))
        self.assertEqual(self.stage("--remove", "--apply")[0], 1)

    def test_wrong_places_and_names(self):
        self.assertIn("no skill named nope", self.stage("nope")[1])
        self.assertEqual(self.stage("ready", "--revision", "nope")[0], 1)
        for folder in (ROOT, self.project.parent):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(stage_skills.main([str(folder)]), 1)


if __name__ == "__main__":
    unittest.main()
