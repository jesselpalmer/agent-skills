"""Check that the cleanup assessment finds every reason to keep something, and changes nothing."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_delivery import GitCase

SCRIPT = Path(__file__).resolve().parents[1] / "skills/prune/scripts/assess.py"


class Assessment(GitCase):
    def setUp(self):
        super().setUp()
        (self.repo / ".gitignore").write_text("*.log\n")
        self.commit("start", kept="x")
        self.path = self.root / "topic"
        self.git("worktree", "add", "-q", "-b", "topic", str(self.path))
        self.tip = self.commit("work", cwd=self.path, new="x")
        self.git("merge", "-q", "--ff-only", "topic")

    def assess(self, *args, cwd=None, target="main", status=0):
        command = [sys.executable, "-B", str(SCRIPT), "--target", target, *map(str, args)]
        done = subprocess.run(command, cwd=cwd or self.repo, text=True, capture_output=True, check=False)
        self.assertEqual(done.returncode, status, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def both(self, **options):
        return self.assess("--branch", "refs/heads/topic", "--worktree", self.path, **options)["candidates"]

    def snapshot(self):
        paths = [p for p in self.root.rglob("*") if p.is_file() and not p.is_symlink()]
        return {str(p): (p.stat().st_mtime_ns, p.read_bytes()) for p in paths}

    def keeps(self, words, row=0, **options):
        found = self.both(**options)[row]
        self.assertEqual(found["verdict"], "keep", found)
        self.assertTrue(any(words in reason for reason in found["reasons"]), found["reasons"])

    def test_finished_work_is_clear_and_nothing_changes(self):
        before = self.snapshot()
        rows = self.both()
        self.assertEqual([row["verdict"] for row in rows], ["clear", "clear"], rows)
        self.assertEqual(rows[1]["oid"], self.tip)
        self.assertIn("can go only after the worktree", rows[1]["unknown"][0])
        self.assertEqual(self.snapshot(), before)

    def test_it_never_claims_permission(self):
        found = self.assess("--branch", "refs/heads/topic")
        self.assertIn("the person owns", found["still_to_check"][0])
        self.assertEqual(found["candidates"][0]["verdict"], "keep", "its worktree is not in the removal set")

    def test_files_that_would_be_lost(self):
        for name, words in (("new", "1 changed"), ("extra", "1 untracked"), ("debug.log", "1 ignored")):
            with self.subTest(name=name):
                path = self.path / name
                old = path.read_text() if path.exists() else None
                path.write_text("private words")
                self.keeps(words)
                self.assertNotIn("private words", json.dumps(self.both()))
                path.write_text(old) if old else path.unlink()

    def test_hidden_edits_and_nested_repositories(self):
        self.git("update-index", "--skip-worktree", "new", cwd=self.path)
        self.keeps("hidden from status")
        self.git("update-index", "--no-skip-worktree", "new", cwd=self.path)
        self.git("init", "-q", str(self.path / "inner"))
        self.keeps("another repository")

    def test_states_of_the_checkout(self):
        self.git("worktree", "lock", str(self.path))
        self.keeps("locked")
        self.git("worktree", "unlock", str(self.path))
        self.keeps("current checkout", cwd=self.path)
        self.git("switch", "-q", "--detach", cwd=self.path)
        self.keeps("detached")
        row = self.assess("--worktree", self.repo)["candidates"][0]
        self.assertIn("primary checkout", " ".join(row["reasons"]))

    def test_an_unfinished_operation(self):
        self.commit("other side", new="other")
        self.git("switch", "-q", "main")
        subprocess.run(["git", "merge", "-q", "--no-commit", "--no-ff", "main"], cwd=self.path, check=False)
        if (self.repo / ".git/worktrees/topic/MERGE_HEAD").exists():
            self.keeps("MERGE_HEAD")
        else:
            (self.repo / ".git/worktrees/topic/BISECT_LOG").write_text("")
            self.keeps("BISECT_LOG")

    def test_unmerged_and_advanced_tips(self):
        self.commit("later", cwd=self.path, later="x")
        self.keeps("not in the target")
        self.keeps("not in the target", row=1)

    def test_amended_work_only_a_reflog_remembers(self):
        lost = self.commit("draft", cwd=self.path, draft="x")
        self.git("reset", "-q", "--hard", self.tip, cwd=self.path)
        self.keeps(lost[:12])
        self.keeps(lost[:12], row=1)
        # Another ref that stays makes it safe. One that is also going does not.
        self.git("branch", "backup", lost)
        self.assertEqual({row["verdict"] for row in self.both()}, {"clear"})
        rows = self.assess("--branch", "refs/heads/topic", "--branch", "refs/heads/backup", "--worktree", self.path)
        self.assertEqual({row["verdict"] for row in rows["candidates"]}, {"keep"})

    def test_a_squash_merge_needs_other_evidence(self):
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.commit("squashed", new="x", more="y")
        self.keeps("needs the host's record", row=1)

    def test_a_missing_reflog_is_unknown_not_clear(self):
        (self.repo / ".git/logs/refs/heads/topic").unlink()
        self.assertEqual(self.both()[1]["verdict"], "unknown")

    def test_symbolic_refs_defaults_and_targets(self):
        self.git("symbolic-ref", "refs/heads/alias", "refs/heads/topic")
        self.keeps("points to it", row=1)
        row = self.assess("--branch", "refs/heads/alias")["candidates"][0]
        self.assertIn("symbolic ref", row["reasons"][0])
        row = self.assess("--branch", "refs/heads/main")["candidates"][0]
        self.assertIn("it is the target", row["reasons"])
        self.assertEqual(self.assess("--branch", "refs/heads/none")["candidates"][0]["verdict"], "absent")
        self.assertEqual(self.assess("--branch", "topic")["candidates"][0]["verdict"], "keep")

    def test_a_shallow_history_is_not_proof(self):
        clone = self.root / "shallow"
        self.git("clone", "-q", "--depth=1", f"file://{self.repo}", str(clone))
        self.git("branch", "extra", cwd=clone)
        row = self.assess("--branch", "refs/heads/extra", cwd=clone)["candidates"][0]
        self.assertEqual(row["verdict"], "unknown")

    def test_a_missing_folder_and_a_link(self):
        os.rename(self.path, self.root / "moved")
        self.keeps("missing")
        os.symlink(self.root / "moved", self.path)
        self.assertEqual(self.both()[0]["verdict"], "keep")

    def test_repository_programs_do_not_run(self):
        self.git("config", "filter.x.clean", f"touch {self.root}/ran; cat")
        self.git("config", "core.fsmonitor", f"touch {self.root}/ran")
        (self.repo / ".git/info/attributes").write_text("* filter=x\n")
        self.keeps("its own Git filters")
        self.assertFalse((self.root / "ran").exists())

    def test_a_bare_repository(self):
        bare = self.root / "bare.git"
        self.git("clone", "-q", "--bare", str(self.repo), str(bare))
        rows = self.assess("--branch", "refs/heads/main", "--branch", "refs/heads/topic", cwd=bare)["candidates"]
        self.assertIn("HEAD", " ".join(rows[0]["reasons"]))
        self.assertEqual(rows[1]["verdict"], "unknown", "a bare repository keeps no reflog")

    def test_an_unusable_target(self):
        self.assertIn("not a commit", self.assess("--branch", "refs/heads/topic", target="gone", status=3)["error"])


if __name__ == "__main__":
    unittest.main()
