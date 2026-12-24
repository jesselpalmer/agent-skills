"""Check the copies that scripts/stage_skills.py makes, in throwaway repositories."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import stage_skills

import install


class Project(unittest.TestCase):
    """An empty repository to copy skills into."""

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

    def refused(self, *args):
        """Nothing in the project changes, and the reason comes back."""
        before = self.snapshot()
        code, text = self.stage(*args, "--apply")
        self.assertEqual(code, 1, text)
        self.assertEqual(self.snapshot(), before)
        return text


@unittest.skipUnless((ROOT / ".git").exists(), "copies come from a commit, and this is no Git checkout")
class StageSkills(Project):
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

    def test_a_claude_folder_that_is_a_link_is_refused(self):
        elsewhere = self.project.parent / "home"
        elsewhere.mkdir()
        (self.project / ".claude").symlink_to(elsewhere)
        self.assertIn("is a link", self.refused("ready"))
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_copy_that_became_a_link_is_left_alone(self):
        # The files behind the link still match the manifest, but they are somebody's own now.
        self.stage("ready", "--apply")
        elsewhere = self.project.parent / "ready"
        (self.skills / "ready").rename(elsewhere)
        (self.skills / "ready").symlink_to(elsewhere)
        kept = {path: path.read_bytes() for path in elsewhere.rglob("*") if path.is_file()}
        for args in (("--remove",), ("ready",)):
            with self.subTest(args=args):
                self.assertIn("ready/SKILL.md was changed", self.refused(*args))
                self.assertEqual({path: path.read_bytes() for path in kept if path.exists()}, kept)

    def test_a_manifest_cannot_reach_files_outside_the_copies(self):
        self.stage("ready", "--apply")
        manifest = self.skills / stage_skills.MANIFEST
        kept = json.loads(manifest.read_text())
        mine = self.project / "README.md"
        mine.write_text("mine\n")
        # The digest is right, so only the path shows that this file was never one of the copies.
        kept["files"]["ready/../../../README.md"] = stage_skills.digest(b"mine\n")
        manifest.write_text(json.dumps(kept))
        self.assertIn("it lists", self.refused("--remove"))
        self.assertEqual(mine.read_text(), "mine\n")

    def test_a_manifest_that_is_a_link_is_refused(self):
        self.stage("ready", "--apply")
        manifest = self.skills / stage_skills.MANIFEST
        elsewhere = self.project.parent / "manifest.json"
        manifest.rename(elsewhere)
        manifest.symlink_to(elsewhere)
        before = elsewhere.read_bytes()
        for args in (("--remove",), ("triage",)):
            with self.subTest(args=args):
                self.assertIn("it is a link", self.refused(*args))
                self.assertEqual(elsewhere.read_bytes(), before)

    def test_a_file_that_is_new_in_a_skill_does_not_replace_theirs(self):
        self.stage("ready", "--apply")
        manifest = self.skills / stage_skills.MANIFEST
        kept = json.loads(manifest.read_text())
        # As if the copied commit had no such file yet, and they wrote their own in its place.
        del kept["files"]["ready/agents/openai.yaml"]
        manifest.write_text(json.dumps(kept))
        (self.skills / "ready/agents/openai.yaml").write_text("mine\n")
        self.assertIn("ready/agents/openai.yaml was changed or added here", self.refused("ready"))

    def test_wrong_places_and_names(self):
        self.assertIn("no skill named nope", self.stage("nope")[1])
        self.assertEqual(self.stage("ready", "--revision", "nope")[0], 1)
        for folder in (ROOT, self.project.parent):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(stage_skills.main([str(folder)]), 1)


class Source(Project):
    """What is read from Codepail, with a small repository in its place."""

    def setUp(self):
        super().setUp()
        self.source = self.project.parent / "codepail"
        self.source.mkdir()
        self.git("init", "-q")
        place = patch.object(stage_skills, "ROOT", self.source)
        place.start()
        self.addCleanup(place.stop)

    def git(self, *args):
        who = ("-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false")
        done = subprocess.run(["git", *who, *args], cwd=self.source, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def write(self, name, text):
        path = self.source / "skills" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def test_copies_come_from_the_named_commit(self):
        copy = self.skills / "ready/SKILL.md"
        self.write("ready/SKILL.md", "first\n")
        first = self.commit()
        self.write("ready/SKILL.md", "second\n")
        second = self.commit()
        self.write("ready/SKILL.md", "not committed\n")
        for args, text, revision in ((("--revision", first), "first\n", first), ((), "second\n", second)):
            with self.subTest(text=text):
                code, said = self.stage("ready", *args, "--apply")
                self.assertEqual(code, 0, said)
                self.assertEqual(copy.read_text(), text)
                manifest = json.loads((self.skills / stage_skills.MANIFEST).read_text())
                self.assertEqual(manifest["revision"], revision)

    def test_a_script_stays_executable(self):
        self.write("ready/SKILL.md", "text\n")
        self.write("ready/scripts/run.sh", "#!/bin/sh\n").chmod(0o755)
        self.commit()
        self.assertEqual(self.stage("ready", "--apply")[0], 0)
        self.assertEqual((self.skills / "ready/scripts/run.sh").stat().st_mode & 0o777, 0o755)
        self.assertEqual((self.skills / "ready/SKILL.md").stat().st_mode & 0o777, 0o644)

    def test_a_link_in_a_skill_is_not_copied(self):
        self.write("ready/SKILL.md", "text\n")
        (self.source / "skills/ready/notes.md").symlink_to("/etc/hosts")
        self.commit()
        self.assertIn("skills/ready/notes.md is a link", self.refused("ready"))

    def test_a_skill_is_not_copied_without_a_sibling_it_reads(self):
        # The installer's list has no prerequisite for ready, so only its text shows that it needs panel.
        self.write("ready/SKILL.md", "Read [panel](../panel/SKILL.md).\n")
        self.write("panel/SKILL.md", "text\n")
        self.commit()
        self.assertIn("needs panel", self.refused("ready"))
        self.assertEqual(self.stage("ready", "panel", "--apply")[0], 0)
        self.assertEqual(self.folders(), ["panel", "ready"])


if __name__ == "__main__":
    unittest.main()
