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

    def needs_proof(self, words, row=0, **options):
        found = self.both(**options)[row]
        self.assertEqual(found["verdict"], "needs-proof", found)
        self.assertIn(words, " ".join(found["proof_needed"]))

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
        self.needs_proof("detached")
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

    def test_a_default_branch(self):
        self.git("update-ref", "refs/remotes/origin/topic", self.tip)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/topic")
        self.keeps("default branch", row=1)

    def test_private_refs_and_submodules(self):
        self.git("update-ref", "refs/worktree/mine", self.tip, cwd=self.path)
        self.keeps("refs of its own")
        self.git("update-ref", "-d", "refs/worktree/mine", cwd=self.path)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.tip},sub", cwd=self.path)
        self.keeps("submodules")

    def test_unmerged_and_advanced_tips(self):
        self.commit("later", cwd=self.path, later="x")
        self.needs_proof("not in the target")
        self.needs_proof("not in the target", row=1)

    def test_amended_work_only_a_reflog_remembers(self):
        lost = self.commit("draft", cwd=self.path, draft="x")
        self.git("reset", "-q", "--hard", self.tip, cwd=self.path)
        self.keeps(lost[:12])
        self.keeps(lost[:12], row=1)
        # Another ref that stays makes it safe. One that is also going does not.
        self.git("branch", "backup", lost)
        self.assertEqual({row["verdict"] for row in self.both()}, {"clear"})
        rows = self.assess("--branch", "refs/heads/topic", "--branch", "refs/heads/backup", "--worktree", self.path)
        self.assertEqual([row["verdict"] for row in rows["candidates"]], ["keep", "keep", "needs-proof"])

    def test_a_squash_merge_needs_other_evidence(self):
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.commit("squashed", new="x", more="y")
        self.needs_proof("needs the host's record", row=1)
        self.needs_proof("is not in the target")
        # The host's record covers the work that was merged, but not an earlier draft of it.
        lost = self.commit("draft", cwd=self.path, draft="x")
        self.git("reset", "-q", "--hard", self.tip, cwd=self.path)
        self.keeps(lost[:12])
        self.keeps(lost[:12], row=1)

    def test_a_branch_that_a_bisect_or_rebase_will_return_to(self):
        self.git("worktree", "remove", str(self.path))
        other = self.root / "other"
        self.git("worktree", "add", "-q", str(other), "topic")
        self.git("bisect", "start", cwd=other)
        self.git("switch", "-q", "--detach", cwd=other)
        row = self.assess("--branch", "refs/heads/topic")["candidates"][0]
        self.assertIn("BISECT_START", " ".join(row["reasons"]))
        self.git("switch", "-q", "topic", cwd=other)
        self.git("bisect", "reset", cwd=other)
        self.git("switch", "-q", "--detach", cwd=other)
        self.assertEqual(self.assess("--branch", "refs/heads/topic")["candidates"][0]["verdict"], "clear")
        folder = self.repo / ".git/worktrees/other/rebase-merge"
        folder.mkdir()
        (folder / "head-name").write_text("refs/heads/topic\n")
        self.assertEqual(self.assess("--branch", "refs/heads/topic")["candidates"][0]["verdict"], "keep")

    def test_a_worktree_replaced_by_another_repository(self):
        os.rename(self.path, self.root / "moved")
        self.git("clone", "-q", str(self.repo), str(self.path))
        self.keeps("not the worktree that Git registered")

    def test_submodule_work_left_in_the_private_folder(self):
        (self.repo / ".git/worktrees/topic/modules/sub").mkdir(parents=True)
        self.keeps("submodule repositories")

    def test_a_remote_tracking_ref_alone_is_no_backup(self):
        lost = self.commit("pushed", cwd=self.path, pushed="x")
        self.git("update-ref", "refs/remotes/origin/topic", lost)
        self.git("reset", "-q", "--hard", self.tip, cwd=self.path)
        rows = self.both()
        self.assertEqual([row["verdict"] for row in rows], ["unknown", "keep"], "its worktree stays, so it is in use")
        self.assertIn(lost[:12], rows[1]["unknown"][-1])
        rows = self.assess(
            "--branch", "refs/heads/topic", "--worktree", self.path, "--also-removing", "refs/remotes/origin/topic"
        )["candidates"]
        self.assertEqual({row["verdict"] for row in rows}, {"keep"})

    def test_refs_that_pass_are_no_backup(self):
        lost = self.commit("kept nowhere", cwd=self.path, extra="x")
        self.git("reset", "-q", "--hard", self.tip, cwd=self.path)
        for ref in ("refs/stash", "refs/bisect/bad"):
            self.git("update-ref", ref, lost)
            self.keeps(lost[:12])
            self.git("update-ref", "-d", ref)
        self.git("update-ref", "refs/prefetch/remotes/origin/topic", lost)
        self.assertEqual(self.both()[0]["verdict"], "unknown")

    def test_an_ordinary_fetch_does_not_hold_a_worktree(self):
        other = self.git("commit-tree", "-m", "a colleague's work", "main^{tree}")
        line = f"{other}\tnot-for-merge\tbranch 'other' of ../origin\n"
        (self.repo / ".git/worktrees/topic/FETCH_HEAD").write_text(line)
        self.assertEqual([row["verdict"] for row in self.both()], ["clear", "clear"])

    def test_a_rebase_that_will_move_other_branches(self):
        self.git("branch", "low")
        self.assertEqual(self.assess("--branch", "refs/heads/low")["candidates"][0]["verdict"], "clear")
        folder = self.repo / ".git/worktrees/topic/rebase-merge"
        folder.mkdir()
        (folder / "update-refs").write_text(f"refs/heads/low\n{self.tip}\n{self.tip}\n")
        self.assertEqual(self.assess("--branch", "refs/heads/low")["candidates"][0]["verdict"], "keep")

    def test_candidates_at_one_tip_are_not_each_others_backup(self):
        self.git("worktree", "remove", str(self.path))
        tip = self.git("commit-tree", "-p", "main", "-m", "only here", "main^{tree}")
        for name in ("one", "two"):
            self.git("branch", name, tip)
            (self.repo / f".git/logs/refs/heads/{name}").write_text("")
        both = ("--branch", "refs/heads/one", "--branch", "refs/heads/two")
        for target in (tip, "one^0"):
            rows = self.assess(*both, target=target)["candidates"]
            self.assertEqual([row["verdict"] for row in rows], ["keep", "keep"], rows)

    def test_a_commit_only_fetch_head_remembers(self):
        lost = self.git("commit-tree", "-m", "fetched", "main^{tree}")
        (self.repo / ".git/worktrees/topic/FETCH_HEAD").write_text(f"{lost}\t\tbranch 'x' of y\n")
        self.keeps(lost[:12])

    @unittest.skipIf(os.geteuid() == 0, "root can read every folder")
    def test_an_unreadable_folder_is_unknown(self):
        # Git warns about it and goes on, so only the warning shows that something may be there.
        folder = self.path / "closed"
        folder.mkdir()
        (folder / "work").write_text("x")
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        self.assertEqual(self.both()[0]["verdict"], "unknown")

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

    def test_reftable_storage_is_never_clear(self):
        # Its reflogs aren't files, so commits that only a reflog remembers can't be seen.
        self.use_reftables()
        self.path = self.root / "topic2"
        self.commit("start", kept="x")
        self.git("worktree", "add", "-q", "-b", "topic", str(self.path))
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "amended", cwd=self.path)
        self.git("merge", "-q", "--no-edit", "topic")
        worktree, branch = self.both()
        self.assertEqual(worktree["verdict"], "unknown", worktree)
        self.assertNotEqual(branch["verdict"], "clear", branch)
        for row in (worktree, branch):
            self.assertIn("the ref storage isn't the files format", " ".join(row["unknown"]))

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
        row = self.assess("--branch", "refs/heads/main", cwd=bare)["candidates"][0]
        self.assertIn("HEAD", " ".join(row["reasons"]))
        row = self.assess("--branch", "refs/heads/topic", cwd=bare)["candidates"][0]
        self.assertEqual(row["verdict"], "unknown", "a bare repository keeps no reflog")

    def test_an_unusable_target(self):
        self.assertIn("not a commit", self.assess("--branch", "refs/heads/topic", target="gone", status=3)["error"])


if __name__ == "__main__":
    unittest.main()
