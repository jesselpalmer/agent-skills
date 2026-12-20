"""Check the Conventional Commits checker used by CI and the commit-msg hook."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/check_commits.py"
sys.path.insert(0, str(SCRIPT.parent))

import check_commits


class HeaderTests(unittest.TestCase):
    def test_accepts_conventional_headers(self):
        for header in (
            "feat: add the retro skill",
            "fix(installer): keep links when the target exists",
            "docs(readme)!: drop the old install path",
            "chore!: require Python 3.10",
            "ci: run the commit check on pull requests",
            "revert: feat: add the retro skill",
        ):
            with self.subTest(header=header):
                self.assertEqual(check_commits.header_errors(header), [])

    def test_rejects_other_headers(self):
        for header, expected in (
            ("Add the retro skill", "must look like"),
            ("feature: add the retro skill", 'unknown type "feature"'),
            ("Feat: add the retro skill", "must look like"),
            ("fix(Installer): keep links", "scope"),
            ("fix(): keep links", "scope"),
            ("fix: ", "empty"),
            ("fix:keep links", "must look like"),
            ("fix: keep links.", "period"),
            ("docs: " + "x" * 70, "characters"),
        ):
            with self.subTest(header=header):
                errors = check_commits.header_errors(header)
                self.assertTrue(any(expected in error for error in errors), errors)


class MessageTests(unittest.TestCase):
    def test_body_needs_a_blank_line(self):
        self.assertEqual(check_commits.message_errors("fix: a\n\nWhy it changed."), [])
        self.assertIn(
            "leave a blank line between the header and the body",
            check_commits.message_errors("fix: a\nWhy it changed."),
        )

    def test_autosquash_commits_pass_only_locally(self):
        self.assertEqual(check_commits.message_errors("fixup! fix: a", allow_autosquash=True), [])
        self.assertTrue(check_commits.message_errors("fixup! fix: a"))

    def test_strip_comments(self):
        text = "fix: a\n\nbody\n# Please enter the commit message\n# ------------------------ >8 ------------------------\ndiff"
        self.assertEqual(check_commits.strip_comments(text), "fix: a\n\nbody")


def run(*args, cwd=ROOT):
    return subprocess.run([sys.executable, str(SCRIPT), *args], check=False, cwd=cwd, capture_output=True, text=True)


class CommandTests(unittest.TestCase):
    def test_title(self):
        self.assertEqual(run("--title", "docs: add CONTRIBUTING.md").returncode, 0)
        result = run("--title", "Add CONTRIBUTING.md")
        self.assertEqual(result.returncode, 1)
        self.assertIn("CONTRIBUTING.md", result.stderr)

    def test_message_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "COMMIT_EDITMSG"
            for message, code in (
                ("feat: add a skill\n# comment\n", 0),
                ("Merge branch 'main' into topic\n", 0),
                ("Add a skill\n", 1),
            ):
                with self.subTest(message=message):
                    path.write_text(message, encoding="utf-8")
                    self.assertEqual(run("--message-file", str(path)).returncode, code)

    def test_range_skips_merge_commits(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.com",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
            }

            def git(*args):
                subprocess.run(["git", *args], cwd=tmp, env=env, check=True, capture_output=True)

            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "Initial commit")
            git("checkout", "-q", "-b", "topic")
            git("commit", "-q", "--allow-empty", "-m", "feat: add a skill")
            git("checkout", "-q", "main")
            git("commit", "-q", "--allow-empty", "-m", "fix: repair a link")
            git("merge", "-q", "--no-ff", "-m", "Merge branch 'topic'", "topic")

            def check(revision_range):
                return subprocess.run(
                    [sys.executable, str(SCRIPT), "--range", revision_range],
                    check=False,
                    cwd=tmp,
                    env=env,
                    capture_output=True,
                    text=True,
                )

            self.assertEqual(check("HEAD~2..HEAD").returncode, 0)
            result = check("HEAD")
            self.assertEqual(result.returncode, 1)
            self.assertIn("Initial commit", result.stderr)
            self.assertNotIn("add a skill", result.stderr)


if __name__ == "__main__":
    unittest.main()
