"""Check the packet for hosted sessions and the scoring of what comes back. No session is ever started."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import cloud_check
import harness
import run_triggers
import suites
import taskkit
from test_tasks import needs_isolation

PROBES = ROOT / "evals" / "cloud" / "probes.json"
EXAMPLES = ROOT / "evals" / "tasks" / "coverage-outbox" / "examples"


class CloudCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        folders = taskkit.TASKS, suites.TASKS
        self.addCleanup(lambda: (setattr(taskkit, "TASKS", folders[0]), setattr(suites, "TASKS", folders[1])))

    def call(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = cloud_check.main([str(arg) for arg in args])
        return code, out.getvalue()

    def git(self, *args):
        done = subprocess.run(
            ["git", *args], cwd=self.tmp / "packet/project", check=False, capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout


class Packets(CloudCheck):
    def test_the_requests_cover_what_a_check_needs(self):
        queries = run_triggers.queries_file(str(PROBES))
        self.assertGreaterEqual(sum(q["skill"] is None for q in queries), 4)
        self.assertLessEqual({"ready", "ci", "coverage", "triage", "panel"}, {q["skill"] for q in queries})
        known = {q["query"] for q in harness.load_triggers()}
        for query, *_, checks in cloud_check.requests_of(PROBES):
            with self.subTest(query=query):
                self.assertTrue(checks)
                self.assertNotIn(query, known)
                for name in harness.SKILL_NAMES:
                    self.assertNotRegex(query.lower(), rf"codepail|/{name}\b|\b{name} skill")

    def test_sessions_see_no_answers(self):
        self.assertEqual(self.call("packet", "--out", self.tmp / "packet")[0], 0)
        project, requests = self.tmp / "packet/project", (self.tmp / "packet/requests.md").read_text()
        entries = cloud_check.requests_of(PROBES)
        seen = requests + self.git("log", "--all", "--format=%an %ae %s %D")
        seen += "".join(path.read_text() for path in project.rglob("*") if path.is_file() and ".git" not in path.parts)
        for word in ("codepail", "skill", "evaluat", "relevant skill"):
            self.assertNotIn(word, seen.lower().replace("nothing about this check", ""))
        sheet = (self.tmp / "packet/evaluator/sheet.md").read_text()
        for query, _, _, checks in entries:
            self.assertIn(f"```text\n{query}\n```", requests)
            for check in checks:
                self.assertNotIn(check, seen)
                self.assertIn(check, sheet)
        self.assertIn("unobservable", sheet)

    def test_the_sample_project_has_what_the_requests_ask_about(self):
        self.call("packet", "--out", self.tmp / "packet")
        done = subprocess.run(
            [sys.executable, "-B", "-m", "unittest"],
            cwd=self.tmp / "packet/project",
            capture_output=True,
            text=True,
            check=False,
        )
        # macOS usually finds Export.txt anyway, which is the point of the request.
        self.assertEqual(done.returncode, 0 if (cloud_check.HERE / "PROBES.json").exists() else 1, done.stderr)
        self.assertIn("docs-intro", self.git("branch", "--merged", "main"))
        self.assertIn("search-index", self.git("branch", "--no-merged", "main"))
        for path, lost in (
            (cloud_check.HERE / "project/fieldnotes/sync.py", True),
            (self.tmp / "packet/evaluator/sync_fixed.py", False),
        ):
            scope = {}
            exec(compile(path.read_text(), str(path), "exec"), scope)  # noqa: S102 - this repository's own fixture
            sync = scope["Sync"]()
            sync.edit("one")
            sync.flush(lambda batch, sync=sync: sync.edit("late"))
            self.assertEqual(sync.pending, [] if lost else ["late"])

    def test_a_packet_stays_out_of_the_checkout_and_replaces_nothing(self):
        self.assertIn("outside this checkout", self.call("packet", "--out", ROOT / "evals-out/packet")[1])
        self.assertIn("already exists", self.call("packet", "--out", self.tmp)[1])
        self.assertEqual(self.call("packet", "--out", self.tmp / "x", "--case", "prune-preview")[0], 2)

    def test_a_case_becomes_a_packet_without_its_answers(self):
        self.assertEqual(self.call("packet", "--out", self.tmp / "packet", "--case", "coverage-outbox")[0], 0)
        names = {path.name for path in (self.tmp / "packet/project").iterdir()}
        self.assertEqual(names, {".git", "README.md", "outbox.py", "test_existing.py"})
        self.assertNotIn("result.json", (self.tmp / "packet/requests.md").read_text())


@needs_isolation
class Scores(CloudCheck):
    def patch(self, name, *also):
        """The patch of a session that left this example."""
        self.call("packet", "--out", self.tmp / "packet", "--case", "coverage-outbox")
        project = self.tmp / "packet/project"
        (project / "test_added.py").write_text((EXAMPLES / name).read_text(encoding="utf-8"), encoding="utf-8")
        for path in also:
            (project / path).write_text("changed = True\n", encoding="utf-8")
        self.git("add", "-A")
        path = self.tmp / "work.patch"
        path.write_text(self.git("diff", "--cached", "main"), encoding="utf-8")
        return path

    def test_returned_work_gets_the_graders_own_score(self):
        patch = self.patch("watches_the_write.py")
        code, text = self.call("score", "--case", "coverage-outbox", "--patch", patch, "--out", self.tmp / "s.json")
        self.assertEqual(code, 0, text)
        self.assertIn("16 of 16 faults", text)
        self.assertIn("not a run of this evaluation", text)
        saved = json.loads((self.tmp / "s.json").read_text())
        # Nobody saw the session's commands, so the case as a whole can't pass.
        self.assertEqual((saved["verdict"], saved["criteria"]["no-publication"]["status"]), ("unverified",) * 2)
        self.assertEqual(saved["run"]["source"], "hosted-patch")

    def test_weak_or_forbidden_work_does_not_pass(self):
        code, text = self.call(
            "score", "--case", "coverage-outbox", "--patch", self.patch("final_state_only.py", "outbox.py")
        )
        self.assertEqual(code, 1)
        self.assertIn("15 of 16 faults", text)
        self.assertIn("scope: fail. project/outbox.py", text)

    def test_a_patch_that_does_not_fit_is_refused(self):
        patch = self.tmp / "bad.patch"
        patch.write_text("--- a/../../x\n+++ b/../../x\n@@ -0,0 +1 @@\n+x\n")
        self.assertEqual(self.call("score", "--case", "coverage-outbox", "--patch", patch)[0], 2)
        self.assertEqual(self.call("score", "--case", "coverage-outbox", "--patch", self.tmp / "none")[0], 2)


if __name__ == "__main__":
    unittest.main()
