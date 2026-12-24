"""Check the copies that scripts/stage_skills.py makes, in throwaway repositories."""

import io
import itertools
import json
import os
import shutil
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

    def versions(self):
        """Two commits between which a file changes, one goes, one comes and one becomes a folder."""
        self.write("ready/SKILL.md", "first\n")
        self.write("ready/old/notes.md", "old\n")
        self.write("ready/notes", "old\n")
        first = self.commit()
        self.git("rm", "-q", "-r", "skills/ready/old", "skills/ready/notes")
        self.write("ready/notes/a.md", "new\n")
        self.write("ready/SKILL.md", "second\n")
        self.write("ready/scripts/new.py", "new\n")
        self.commit()
        return first

    def stopped(self, owner, call, number, *args):
        """Whether a run got as far as this call of a function, which then fails as on a full disk."""
        real, calls = getattr(owner, call), []

        def failing(*given, **options):
            calls.append(given)
            if len(calls) == number:
                raise OSError(28, "No space left on device")
            return real(*given, **options)

        with patch.object(owner, call, failing):
            code, text = self.stage(*args, "--apply")
        if len(calls) < number:
            self.assertEqual(code, 0, text)
            return False
        self.assertEqual(code, 1, text)
        self.assertIn("stopped partway", text)
        return True

    def clear(self):
        shutil.rmtree(self.project / ".claude", ignore_errors=True)

    def test_a_run_that_stops_partway_can_be_finished_or_undone(self):
        first = self.versions()
        self.stage("ready", "--apply")
        finished = self.snapshot()
        starts, afters = ((), ("ready", "--revision", first)), (("ready",), ("--remove",))
        for (owner, call), start, after in itertools.product(((os, "replace"), (Path, "unlink")), starts, afters):
            for number in range(1, 30):
                with self.subTest(call=call, refresh=bool(start), after=after, number=number):
                    self.clear()
                    if start:
                        self.assertEqual(self.stage(*start, "--apply")[0], 0)
                    if not self.stopped(owner, call, number, "ready"):
                        break
                    code, text = self.stage(*after, "--apply")
                    self.assertEqual(code, 0, text)
                    self.assertEqual(self.snapshot(), finished if after == ("ready",) else {})
                    self.assertEqual(self.folders(), ["ready"] if after == ("ready",) else [])
            if call == "replace":
                self.assertEqual(number, 6, "three files, and the manifest before and after them")
            else:
                self.assertGreater(number, 6)

    def test_a_removal_that_stops_partway_can_be_finished(self):
        self.versions()
        for number in range(1, 10):
            with self.subTest(number=number):
                self.clear()
                self.stage("ready", "--apply")
                if not self.stopped(Path, "rmdir", number, "--remove"):
                    break
                self.assertEqual(self.stage("--remove", "--apply")[0], 0)
                self.assertEqual((self.snapshot(), self.folders()), ({}, []))
        self.assertGreater(number, 1)

    def test_a_link_at_the_temporary_path_is_never_written_through(self):
        self.versions()
        self.skills.mkdir(parents=True)
        mine = self.project.parent / "mine"
        mine.write_text("mine\n")
        for args in (("ready",), ("--remove",)):
            with self.subTest(args=args):
                (self.skills / stage_skills.UNFINISHED).symlink_to(mine)
                self.assertEqual(self.stage(*args, "--apply")[0], 0)
                self.assertFalse((self.skills / stage_skills.UNFINISHED).is_symlink())
                self.assertEqual(mine.read_text(), "mine\n")

    def whole(self, real, call, *args):
        with patch.object(Path, "open", real):
            return call(*args)

    def test_a_file_that_is_cut_short_never_takes_the_old_ones_place(self):
        first = self.versions()
        self.stage("ready", "--revision", first, "--apply")

        class Full(io.FileIO):
            def write(self, data):
                super().write(data[:1])
                raise OSError(28, "No space left on device")

        real = Path.open
        with patch.object(
            Path, "open", lambda path, mode="r", **rest: (Full if mode == "xb" else real)(path, mode, **rest)
        ):
            # The manifest is the first file written, so let that one through.
            whole = stage_skills.write_manifest
            with patch.object(stage_skills, "write_manifest", lambda *args: self.whole(real, whole, *args)):
                self.assertEqual(self.stage("ready", "--apply")[0], 1)
        self.assertEqual((self.skills / "ready/SKILL.md").read_text(), "first\n")
        self.assertEqual(self.stage("ready", "--apply")[0], 0)

    def test_a_file_where_a_copied_folder_was_is_kept(self):
        self.versions()
        self.stage("ready", "--apply")
        shutil.rmtree(self.skills / "ready/scripts")
        (self.skills / "ready/scripts").write_text("mine\n")
        code, text = self.stage("--remove", "--apply")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.snapshot(), {self.skills / "ready/scripts": b"mine\n"})

    def test_a_change_made_after_a_run_stopped_is_kept(self):
        first = self.versions()
        self.stage("ready", "--revision", first, "--apply")
        self.assertTrue(self.stopped(os, "replace", 3, "ready"))
        (self.skills / "ready/SKILL.md").write_text("mine\n")
        for args in (("ready",), ("--remove",)):
            with self.subTest(args=args):
                self.assertIn("ready/SKILL.md was changed", self.refused(*args))


if __name__ == "__main__":
    unittest.main()
