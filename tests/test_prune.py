import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/prune/scripts/delete_local.py"
REF = "refs/heads/topic"


class LocalDeletion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            HOME=tmp.name,
            XDG_CONFIG_HOME=tmp.name,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Test",
            GIT_COMMITTER_NAME="Test",
            GIT_AUTHOR_EMAIL="test@example.org",
            GIT_COMMITTER_EMAIL="test@example.org",
        )
        clean = patch.dict(os.environ, env, clear=True)
        clean.start()
        self.addCleanup(clean.stop)
        self.git("init", "-b", "main")
        self.git("commit", "--allow-empty", "-m", "first")
        self.first = self.git("rev-parse", "HEAD")
        self.git("commit", "--allow-empty", "-m", "second")
        self.head = self.git("rev-parse", "HEAD")
        self.git("branch", "topic")
        self.supported = (
            self.run_cmd(
                "git",
                "-c",
                "hook.probe.event=reference-transaction",
                "-c",
                "hook.probe.command=true",
                "hook",
                "list",
                "reference-transaction",
            ).stdout.strip()
            == "probe"
        )

    def run_cmd(self, *cmd):
        return subprocess.run(cmd, cwd=self.root, text=True, capture_output=True, check=False)

    def git(self, *args):
        result = self.run_cmd("git", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def delete(self, success=False, flags=("--exclusive",), ref=REF):
        result = self.run_cmd(sys.executable, SCRIPT, *flags, ref, self.head)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result

    def hook(self, body):
        path = self.root / ".git/hooks/reference-transaction"
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def test_delete_or_refuse_unsupported_git(self):
        self.git("pack-refs", "--all")
        self.delete(success=self.supported)
        self.assertEqual(self.git("branch", "--list", "topic"), "" if self.supported else "topic")
        self.assertEqual(self.git("rev-parse", "main"), self.head)

    def test_bare_repository_preserves_default_and_linked_branch(self):
        self.git("clone", "--bare", ".", "bare.git")
        self.root /= "bare.git"
        self.delete(ref="refs/heads/main")
        self.git("worktree", "add", "../linked", "topic")
        self.delete()
        self.git("worktree", "remove", "../linked")
        result = self.delete(success=self.supported)
        if self.supported:
            self.assertEqual(result.stderr, "")
        self.assertEqual(self.git("branch", "--list", "topic"), "" if self.supported else "topic")
        self.assertEqual(self.git("symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)

    def test_absence_diagnostics(self):
        if not self.supported:
            self.skipTest("Git lacks configured hooks")
        os.environ["REAL_GIT"] = shutil.which("git")
        wrapper = self.root / "git"
        wrapper.write_text("""#!/bin/sh
if test "$1" = show-ref; then
    echo diagnostic >&2
    if test "$FAIL_LOOKUP" = yes; then
        echo 'error: reference does not exist' >&2
        exit 1
    fi
fi
exec "$REAL_GIT" "$@"
""")
        wrapper.chmod(0o755)
        os.environ["PATH"] = str(self.root) + os.pathsep + os.environ["PATH"]
        os.environ["FAIL_LOOKUP"] = "no"
        self.assertEqual(self.delete(success=True).stderr, "diagnostic\n")
        self.git("branch", "topic")
        os.environ["FAIL_LOOKUP"] = "yes"
        error = self.delete().stderr
        self.assertIn("diagnostic\nerror: reference does not exist", error)
        self.assertIn("absence unverified", error)

    def test_loose_branch_and_merge_refusal(self):
        self.git("switch", "topic")
        self.git("commit", "--allow-empty", "-m", "unmerged")
        self.head = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        self.delete()
        self.assertEqual(self.git("rev-parse", REF), self.head)
        self.git("merge", "--ff-only", "topic")
        self.delete(success=self.supported)
        self.assertEqual(self.git("branch", "--list", "topic"), "" if self.supported else "topic")

    def test_exclusion_and_linked_checkout(self):
        self.delete(flags=())
        self.delete(flags=("--exclusive", "--accept-race"))
        self.git("worktree", "add", "other", "topic")
        self.delete()
        self.assertEqual(self.git("rev-parse", REF), self.head)

    def test_accepted_race_keeps_every_check(self):
        flags = ("--accept-race",)
        self.git("worktree", "add", "other", "topic")
        self.delete(flags=flags)
        self.git("worktree", "remove", "other")
        self.git("switch", "topic")
        self.git("commit", "--allow-empty", "-m", "moved")
        moved = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        self.assertIn("mismatch", self.delete(flags=flags).stderr)
        verified, self.head = self.head, moved
        self.delete(flags=flags)
        self.assertEqual(self.git("rev-parse", REF), moved)
        self.git("branch", "-f", "topic", verified)
        self.head = verified
        if self.supported:
            # An outside writer that moves the branch after the first check is still refused.
            self.hook(f'if test "$1" = preparing; then echo "{self.first}" > .git/{REF}; fi')
            self.delete(flags=flags)
            self.assertEqual((self.root / ".git" / REF).read_text().strip(), self.first)
            (self.root / ".git/hooks/reference-transaction").unlink()
            (self.root / ".git" / REF).write_text(self.head + "\n")
        self.delete(success=self.supported, flags=flags)
        self.assertEqual(self.git("branch", "--list", "topic"), "" if self.supported else "topic")

    def test_checkout_that_races_the_deletion_is_reported(self):
        if not self.supported:
            self.skipTest("Git lacks configured hooks")
        self.git("worktree", "add", "--detach", "other")
        # Git has already checked for checkouts by the time it runs this hook.
        head = self.root / ".git/worktrees/other/HEAD"
        for flag in ("--accept-race", "--exclusive"):
            with self.subTest(flag=flag):
                self.hook(f'if test "$1" = prepared; then echo "ref: {REF}" > "{head}"; fi')
                error = self.delete(flags=(flag,)).stderr
                self.assertIn("a checkout moved to refs/heads/topic", error)
                self.assertIn(self.head, error)
                self.assertEqual(self.git("branch", "--list", "topic"), "")
                (self.root / ".git/hooks/reference-transaction").unlink()
                self.git("branch", "topic", self.head)
                self.assertEqual(self.git("-C", "other", "status", "--porcelain"), "")
                self.git("-C", "other", "checkout", "--detach")

    def test_native_veto(self):
        self.hook('test "$1" != prepared')
        self.delete()
        self.assertEqual(self.git("rev-parse", REF), self.head)

    def test_substitution_during_transaction(self):
        if not self.supported:
            self.skipTest("Git lacks configured hooks")
        for value in (self.first, "ref: refs/heads/main"):
            with self.subTest(value=value):
                # Simulate an outside writer after preflight but before locking.
                self.hook(f'if test "$1" = preparing; then echo "{value}" > .git/{REF}; fi')
                self.delete()
                self.assertEqual((self.root / ".git" / REF).read_text().strip(), value)
                self.assertEqual(self.git("rev-parse", "main"), self.head)
                (self.root / ".git" / REF).write_text(self.head + "\n")

    def test_reftable_storage_is_refused_and_the_branch_stays(self):
        # Git can keep refs in reftables since 2.45, and plans to make that the default in 3.0. The guard
        # rereads refs as the files format locks them, so the helper has to refuse any other storage.
        repo = self.root / "reftable"
        if self.run_cmd("git", "init", "-b", "main", "--ref-format=reftable", str(repo)).returncode:
            self.skipTest("Git lacks reftables")
        self.root = repo
        self.git("commit", "--allow-empty", "-m", "first")
        self.head = self.git("rev-parse", "HEAD")
        self.git("branch", "topic")
        self.assertIn("unsupported backend", self.delete().stderr)
        self.assertEqual(self.git("rev-parse", REF), self.head)
