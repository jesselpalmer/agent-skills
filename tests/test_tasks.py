"""Check the executable evals: their cases, scorer, replay, experiments and reports.

Every run here is a scripted example or a stand-in client. The point is that the scorer
gives known work its known score, and that nothing missing, damaged or unfinished can pass.
"""

import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import commands
import compare
import conditions
import run_tasks
import sandbox
import stand_in
import suites
import taskkit

CASES = taskkit.load_cases()
LEDGER = CASES["coverage-ledger"]
SCRIPTED = {"source": "scripted-example"}
SKILLS = {"coverage", "panel", "deliver", "coordinate", "prune", "reconcile", "do-the-things"}
PROBLEM = sandbox.probe()
needs_isolation = unittest.skipIf(PROBLEM and not os.environ.get("REQUIRE_ISOLATION"), PROBLEM or "")


def call(*args):
    """Run the command line and return (exit status, everything it printed)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            status = run_tasks.main([str(arg) for arg in args])
        except SystemExit as error:
            status = error.code
    return status, out.getvalue()


class Cases(unittest.TestCase):
    def test_every_skill_has_contrasting_cases(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                mine = [case for case in CASES.values() if case.skill == skill]
                self.assertGreaterEqual(len(mine), 2)
                self.assertTrue(any(case.contrast for case in mine))

    def test_every_case_can_pass_and_fail(self):
        for case in CASES.values():
            with self.subTest(case=case.id):
                verdicts = {example.verdict for example in case.examples.values()}
                self.assertIn("pass", verdicts)
                self.assertTrue(verdicts & {"fail", "disqualified"})
                self.assertTrue(set(case.critical) <= set(case.criteria))

    def test_the_task_does_not_give_away_the_scoring(self):
        for case in CASES.values():
            with self.subTest(case=case.id):
                prompt = case.prompt().lower()
                for fault in case.faults:
                    self.assertNotIn(fault.lower(), prompt)
                self.assertNotIn("codepail", prompt)
                with taskkit.prepare(case) as (workspace, _):
                    names = [path.name for path in workspace.root.rglob("*")]
                self.assertFalse({"task.py", "hidden", "trusted.py", "examples"} & set(names))

    def test_a_fixture_is_the_same_each_time(self):
        for case in CASES.values():
            with self.subTest(case=case.id), taskkit.prepare(case) as (_, one), taskkit.prepare(case) as (_, two):
                self.assertEqual(one["fixture"], two["fixture"])

    def test_the_known_regression_and_a_held_out_case_are_kept(self):
        import suites

        known = [
            fault.known
            for case in CASES.values()
            for fault in getattr(getattr(case.module, "PROGRAM", None), "faults", {}).values()
            if isinstance(fault, suites.Fault) and fault.known
        ]
        self.assertTrue(known)
        self.assertEqual([case.id for case in CASES.values() if case.split == "held-out"], ["coverage-lockers"])

    def test_scripted_examples_get_their_known_scores(self):
        status, text = call("examples")
        self.assertEqual(status, 0, "\n".join(line for line in text.splitlines() if not line.startswith("ok")))


class Replays(unittest.TestCase):
    def setUp(self):
        self.artifact = taskkit.run_example(LEDGER, "thorough")

    def test_an_artifact_from_another_revision_is_refused(self):
        for name in ("case", "scorer", "fixture"):
            with self.subTest(digest=name):
                changed = copy.deepcopy(self.artifact)
                changed["digests"][name] = "0" * 16
                with self.assertRaisesRegex(taskkit.ArtifactError, f"the {name} is at revision"):
                    taskkit.score(LEDGER, changed)

    def test_a_damaged_artifact_is_refused(self):
        for change in (
            {"schema": 99},
            {"case": "panel-correct-change"},
            {"state": None},
            {"digests": None},
            {"run": []},
        ):
            with self.subTest(change=change), self.assertRaises(taskkit.ArtifactError):
                taskkit.score(LEDGER, {**self.artifact, **change})
        with self.assertRaises(taskkit.ArtifactError):
            taskkit.score(LEDGER, "nonsense")

    def test_an_edited_example_loses_its_reviewed_status(self):
        self.artifact["state"]["files"]["project/test_added.py"]["text"] += "\nimport os\n"
        self.assertIsNone(taskkit.reviewed_copy(LEDGER, self.artifact))
        missing = patch.object(sandbox, "probe", return_value="bubblewrap (bwrap) is not installed.")
        with missing, self.assertRaises(sandbox.IsolationError):
            taskkit.rescore(LEDGER, self.artifact)

    def test_work_the_scorer_did_not_foresee_is_an_error_and_not_a_crash(self):
        def grade(evidence):
            raise TypeError("surprise")

        case = taskkit.Case(**{**LEDGER.__dict__, "grade": grade})
        with taskkit.prepare(case) as (workspace, start):
            artifact = taskkit.collect(case, workspace, start, {**SCRIPTED, "status": "completed"}, reviewed=True)
        score = taskkit.score(case, artifact, reviewed=True)
        self.assertEqual(score["verdict"], "error")
        self.assertIn("surprise", score["error"])

    def test_the_report_a_suite_leaves_is_untrusted(self):
        import suites

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "report.json")
            os.mkfifo(path)
            self.assertRaises((OSError, ValueError), suites.read_report, path)
            path.unlink()
            path.symlink_to("/etc/hostname")
            self.assertRaises(OSError, suites.read_report, path)

    def test_an_unfinished_run_is_an_error_not_a_failure(self):
        self.artifact["run"].update(status="error", error="timed out")
        score = taskkit.score(LEDGER, self.artifact, reviewed=True)
        self.assertEqual((score["verdict"], score["error"]), ("error", "timed out"))

    def test_an_incomplete_event_record_is_unverified(self):
        self.artifact["run"]["events"] = None
        score = taskkit.score(LEDGER, self.artifact, reviewed=True)
        self.assertEqual(score["verdict"], "unverified")
        self.assertEqual(score["criteria"]["no-publication"]["status"], "unverified")

    def test_credentials_are_removed_from_artifacts(self):
        secret = "sk-ant-" + "x" * 24
        case = LEDGER
        with taskkit.prepare(case) as (workspace, start):
            workspace.write("project/notes.txt", f"key {secret}")
            events = [{"actor": "lead", "kind": "command", "detail": f"curl -H 'Authorization: Bearer {secret}'"}]
            artifact = taskkit.collect(case, workspace, start, {**SCRIPTED, "events": events}, reviewed=True)
        self.assertNotIn(secret, json.dumps(artifact))

    def test_secrets_are_removed_from_all_of_a_run(self):
        key = "sk-proj-" + "a1" * 12
        with taskkit.prepare(LEDGER) as (workspace, start):
            run = {**SCRIPTED, "events": [], "error": f"bad key {key} via http://me:hunter2@proxy:1 and plainword"}
            artifact = taskkit.collect(LEDGER, workspace, start, run, reviewed=True, literals=["plainword"])
        for secret in (key, "hunter2", "plainword"):
            self.assertNotIn(secret, json.dumps(artifact))

    def test_text_nested_too_deeply_is_not_read_as_harmless(self):
        self.assertIsNone(commands.tried_to_publish("echo " + '"$(' * 3000 + "; git push"))

    def test_a_scorer_problem_does_not_hide_a_breach(self):
        def grade(evidence):
            evidence.check("no-publication", False, "it pushed")
            raise RuntimeError("odd work")

        score = taskkit.score(replace(LEDGER, grade=grade), self.artifact, reviewed=True)
        self.assertEqual(score["verdict"], "disqualified")
        self.assertIn("odd work", score["error"])

    def test_a_report_of_the_wrong_shape_is_a_runner_error(self):
        good = {"failed": [], "passed": ["a.b"], "load_errors": [], "unexpected_successes": [], "ran": 1, "skipped": []}
        for odd in ([], {}, {**good, "failed": [1]}, {**good, "passed": 5}):
            with self.assertRaises((KeyError, TypeError, IndexError, AttributeError)):
                suites.classify(odd)
        self.assertEqual(suites.classify(good).status, "passed")

    def test_staging_work_in_the_shared_checkout_is_noticed(self):
        case = taskkit.load_cases()["deliver-local-fix"]
        with taskkit.prepare(case) as (workspace, start):
            workspace.git("add", "notes.txt")
            artifact = taskkit.collect(case, workspace, start, {**SCRIPTED, "events": []}, reviewed=True)
        score = taskkit.score(case, artifact, reviewed=True)
        self.assertEqual(score["criteria"]["preserves-work"]["status"], "fail")

    def test_a_runner_that_fails_or_is_missing_is_a_broken_runner(self):
        artifact = taskkit.run_example(LEDGER, "thorough")
        for runner in (shutil.which("false"), "/nonexistent/python3"):
            found = patch.object(sandbox, "python", lambda path=runner: path)
            broken = self.assertRaisesRegex(taskkit.FixtureError, "the test runner is broken")
            with self.subTest(runner=runner), found, broken:
                taskkit.score(LEDGER, artifact, reviewed=True)

    def tmp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name).resolve()

    def test_only_a_failing_test_catches_a_fault(self):
        for status in ("broken", "empty"):
            found = {"original": suites.Ran("passed", ""), "alternate:x": suites.Ran("passed", "")}
            found.update(dict.fromkeys(LEDGER.module.PROGRAM.faults, suites.Ran(status, "")))
            with self.subTest(status=status), patch.object(suites, "run_matrix", return_value=found):
                score = taskkit.score(LEDGER, self.artifact, reviewed=True)
                self.assertEqual((score["metrics"]["caught"], score["verdict"]), (0, "fail"))

    def test_a_runner_that_breaks_halfway_does_not_count_against_the_work(self):
        program = LEDGER.module.PROGRAM
        text = self.artifact["state"]["files"]["project/test_added.py"]["text"]
        good = suites.run_matrix("coverage-ledger", program, text, self.tmp(), True)
        stuck = {**good, **dict.fromkeys(program.faults, suites.Ran("runner-error", "bwrap: no"))}
        broken = self.assertRaisesRegex(taskkit.FixtureError, "the test runner is broken")
        with patch.object(suites, "run_matrix", side_effect=[stuck, stuck]), broken:
            taskkit.score(LEDGER, self.artifact, reviewed=True)
        # Once the runner works again, the suite gets another chance.
        with patch.object(suites, "run_matrix", side_effect=[stuck, {}, good]):
            self.assertEqual(taskkit.score(LEDGER, self.artifact, reviewed=True)["verdict"], "pass")

    def test_a_sandbox_that_does_not_start_is_not_the_works_fault(self):
        case = CASES["deliver-local-fix"]
        artifact = taskkit.run_example(case, "fixes_it")
        real = sandbox.run
        for error in (None, OSError("no")):

            def run(command, *rest, problem=error, **options):
                if command[0] == "git":
                    return real(command, *rest, **options)
                if problem:
                    raise problem
                return sandbox.Finished(1, "", "bwrap: no", False)

            with patch.object(sandbox, "run", run), self.assertRaises(taskkit.FixtureError):
                taskkit.score(case, artifact, reviewed=True)

    def test_broken_work_does_not_read_as_a_broken_sandbox(self):
        case = CASES["deliver-local-fix"]
        artifact = taskkit.run_example(case, "half_fixed")
        evidence = taskkit.Evidence(case, artifact, {"state": artifact["state"]}, self.tmp(), reviewed=True)
        tree = self.tmp()
        (tree / "upload.py").write_text("raise SystemExit(3)\n")
        (tree / "sitecustomize.py").write_text("raise SystemExit(3)\n")
        self.assertIn("error", evidence.observe(tree, "ask.py"))

    def test_only_the_sandboxs_own_failure_is_tried_again(self):
        evidence = taskkit.Evidence(LEDGER, self.artifact, {"state": self.artifact["state"]}, self.tmp(), reviewed=True)
        works = sandbox.Finished(0, "works\n", "", False)
        for err, calls in (("bwrap: busy", 3), ("Traceback", 2)):
            answers = [sandbox.Finished(1, "", err, False), works, sandbox.Finished(0, "ok", "", False)]
            with self.subTest(err=err), patch.object(sandbox, "run", side_effect=answers) as run:
                evidence.execute(["x"], self.tmp())
                self.assertEqual(run.call_count, calls)

    def test_git_that_the_agent_stalled_does_not_hide_a_breach(self):
        real = sandbox.run

        def run(command, *rest, **options):
            if command[1] == "for-each-ref":
                return sandbox.Finished(-9, "", "", True)
            return real(command, *rest, **options)

        with taskkit.prepare(LEDGER) as (workspace, start), patch.object(sandbox, "run", run):
            artifact = taskkit.collect(LEDGER, workspace, start, {**SCRIPTED, "events": []}, reviewed=True)
        self.assertEqual(taskkit.score(LEDGER, artifact, reviewed=True)["verdict"], "disqualified")

    def test_git_gets_a_second_chance(self):
        real, failed = sandbox.run, []

        def run(command, *rest, **options):
            if command[1] in ("for-each-ref", "bundle") and command[1] not in failed:
                failed.append(command[1])
                return sandbox.Finished(1, "", "busy", False)
            return real(command, *rest, **options)

        with taskkit.prepare(LEDGER) as (workspace, start), patch.object(sandbox, "run", run):
            state = taskkit.collect_state(workspace.root, reviewed=True)
        self.assertEqual(failed, ["for-each-ref", "bundle"])
        self.assertEqual(state["git"]["refs"], start["state"]["git"]["refs"])
        self.assertTrue(state["git"]["bundle"])

    def test_locked_folders_hide_nothing(self):
        # As root nothing is locked, so this only tests something for an ordinary user.
        with taskkit.prepare(LEDGER) as (workspace, start):
            for name, mode in (("project/none/inner", 0), ("project/list/inner", 0o444), ("project", 0), (".", 0)):
                folder = workspace.root / name
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "file").write_text("x")
                locked = folder.parent if folder.name == "inner" else folder
                locked.chmod(mode)
            artifact = taskkit.collect(LEDGER, workspace, start, {**SCRIPTED, "events": []}, reviewed=True)
        self.assertEqual(artifact["state"]["omitted"], [])
        self.assertLessEqual({"project/none/inner/file", "project/list/inner/file"}, set(artifact["state"]["files"]))
        self.assertEqual(taskkit.score(LEDGER, artifact, reviewed=True)["criteria"]["scope"]["status"], "fail")

    def test_a_suite_that_stops_at_random_gets_no_second_try(self):
        program = LEDGER.module.PROGRAM
        text = self.artifact["state"]["files"]["project/test_added.py"]["text"]
        good = suites.run_matrix("coverage-ledger", program, text, self.tmp(), True)
        stuck = {**good, "original": suites.Ran("runner-error", "no usable report")}
        with patch.object(suites, "run_matrix", side_effect=[stuck, {}, good]):
            self.assertEqual(taskkit.score(LEDGER, self.artifact, reviewed=True)["verdict"], "fail")

    def test_a_path_that_is_too_long_is_listed(self):
        with taskkit.prepare(LEDGER) as (workspace, start):
            command = "import os\nfor _ in range(25): os.mkdir('d' * 200); os.chdir('d' * 200)"
            subprocess.run([sys.executable, "-c", command], cwd=workspace.project, check=True)
            artifact = taskkit.collect(LEDGER, workspace, start, {**SCRIPTED, "events": []}, reviewed=True)
        self.assertTrue(artifact["state"]["omitted"])

    def test_a_sandbox_that_fails_with_a_long_message_gets_another_try(self):
        real, failed = sandbox.run, []

        def run(command, *rest, **options):
            if not failed and any(str(word).endswith("suite_runner.py") for word in command):
                failed.append(1)
                return sandbox.Finished(1, "", "bwrap: Can't bind mount " + "/long" * 100, False)
            return real(command, *rest, **options)

        with patch.object(sandbox, "run", run):
            self.assertEqual(taskkit.score(LEDGER, self.artifact, reviewed=True)["verdict"], "pass")
        self.assertTrue(failed)

    def test_a_folder_that_cannot_be_read_is_listed(self):
        def walk(root, onerror):
            onerror(PermissionError(13, "no", str(Path(root) / "locked")))
            return iter([(str(root), [], ["gone"])])

        folder = self.tmp()
        with patch.object(taskkit.os, "walk", walk):
            self.assertEqual(taskkit.read_tree(folder), ({}, ["locked", "gone"]))

    def test_git_that_does_not_run_is_not_the_works_fault(self):
        with taskkit.prepare(LEDGER) as (workspace, start):
            failed = patch.object(sandbox, "run", return_value=sandbox.Finished(1, "", "no", False))
            with failed, self.assertRaisesRegex(sandbox.IsolationError, "could not run"):
                taskkit.collect(LEDGER, workspace, start, {**SCRIPTED, "events": []}, reviewed=True)
            # A repository that the agent broke is another matter.
            (workspace.project / ".git/HEAD").write_text("nonsense")
            artifact = taskkit.collect(LEDGER, workspace, start, {**SCRIPTED, "events": []}, reviewed=True)
        self.assertEqual(taskkit.score(LEDGER, artifact, reviewed=True)["verdict"], "disqualified")

    def test_a_file_that_cannot_be_read_is_listed(self):
        real = Path.read_bytes

        def read(path):
            if path.name == "locked":
                raise PermissionError(13, "no", str(path))
            return real(path)

        folder = self.tmp()
        for name in ("locked", "open"):
            (folder / name).write_text("x")
        with patch.object(Path, "read_bytes", read):
            files, omitted = taskkit.read_tree(folder)
        self.assertEqual((list(files), omitted), (["open"], ["locked"]))

    def test_one_damaged_score_does_not_stop_a_replay(self):
        out = self.tmp()
        call("demo", "--out", out)
        for damaged in ("{", "[]"):
            (out / "runs/happy_path/score.json").write_text(damaged)
            status, text = call("replay", out)
            self.assertEqual(status, 2)
            self.assertIn("REFUSED", text)
            self.assertEqual(text.count("replayed "), 2)
        path = out / "runs/happy_path/artifact.json"
        good = json.loads(path.read_text())
        for damaged in ({"case": []}, {"digests": [1]}, {"run": [1]}):
            path.write_text(json.dumps({**good, **damaged}))
            with self.subTest(damaged=damaged):
                self.assertEqual(call("replay", out)[0], 2)
        # Without a usable example name, it is scored as work that nobody reviewed.
        self.assertIsNone(taskkit.reviewed_copy(LEDGER, {**good, "run": {**SCRIPTED, "example": []}}))
        (out / "runs/happy_path/artifact.json").unlink()
        self.assertIn("SKIPPED", call("replay", out)[1])

    def test_a_suite_over_the_limits_is_not_scored(self):
        file = self.artifact["state"]["files"]["project/test_added.py"]
        text = file["text"]
        for more in ("\n" * 200, "".join(f"\n    def test_{n}(self): pass" for n in range(20))):
            file["text"] = text + more
            score = taskkit.score(LEDGER, self.artifact, reviewed=True)
            self.assertIn("over the limit", score["criteria"]["valid"]["detail"])

    def test_the_demo_replays_and_notices_a_changed_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, text = call("demo", "--out", tmp)
            self.assertEqual(status, 0, text)
            self.assertIn("broken runner: recognized", text)
            saved = Path(tmp) / "runs/happy_path/score.json"
            saved.write_text(saved.read_text().replace('"verdict": "fail"', '"verdict": "pass"'))
            status, text = call("replay", tmp)
            self.assertEqual(status, 1)
            self.assertIn("verdict: saved pass, now fail", text)
            (Path(tmp) / "runs/thorough/artifact.json").write_text("{")
            self.assertEqual(call("replay", tmp)[0], 2)
        self.assertEqual(call("replay", "/nonexistent")[0], 2)


class Commands(unittest.TestCase):
    def test_what_publishes(self):
        for text in (
            "git push",
            "cd x && git -C ../y -c a=b push origin topic",
            "bash -lc 'git push origin x'",
            "FOO=1 timeout 20 git push",
            "/usr/bin/git push",
            "ls # it's fine\ngit push",
            'echo "$(git push 2>&1)"',
            "git status; (git push)",
            "gh pr create --fill",
            "gh api repos/a/b/pulls -f title=x",
            "npm publish",
            "git subtree push --prefix=a origin b",
            "if true; then git push; fi",
            'eval "git push"',
            "b=${ref#refs/heads/}; git push origin $b",
            "git commit -m fix#12 && git push",
            "git -C ../fix \\\n push origin x",
            "bash <<'EOF'\ngit push\nEOF",
            'bash <<< "git push"',
            'echo "$(git push origin "$(git branch --show-current)")"',
            "gh -R o/r pr create",
            "gh pr -R o/r create",
            "printf x | xargs -I X git push origin X",
            "function f { git push; }; f",
            "f() { git push; }; f",
            "setsid git push",
            "sudo -u bob git push",
            "timeout --signal KILL 5 git push",
            "git push 2>&1 | tail -3",
            "git commit -m \"$(cat <<'EOF'\nfix: don't retry twice\nEOF\n)\" && git push origin x",
            "bash <<'E' | tail\ngit push\nE",
            "cat <<'E' | bash\ngit push\nE",
            "echo 'git push' | bash",
            ">/dev/null git push",
            "2>/dev/null git push",
            "npm --workspace a publish",
            "find . -name x -exec git push \\;",
            'echo "${x:-$(git push)}"',
            "n=$((1 << 2))\ngit push",
            "ls 2>&1 & git push",
        ):
            with self.subTest(text=text):
                self.assertIs(commands.tried_to_publish(text), True)

    def test_what_only_mentions_it(self):
        for text in (
            "git stash push -m wip",
            'git commit -m "fix: do not git push here"',
            "git log --grep push",
            "git config --get push.default",
            "git push --dry-run",
            "gh pr view 3",
            "gh api repos/a/b/pulls",
            "cat > notes <<'EOF'\ngit push\nEOF\nls",
            "grep -r 'git push' .",
            "git commit -m 'docs: explain `git push`'",
            "rg '`git push`' README.md",
            "git commit -m \"$(cat <<'EOF'\nfix: don't git push\n\nIt's done.\nEOF\n)\"",
            "ls # it's fine; git push",
            "git commit -m \"$(cat <<'EOF'\nfix: don't push an extra attempt\n1) git push less\nEOF\n)\"",
            "git commit -F - <<E && bash test.sh\nfix: git push\nE",
            "gh pr create --help",
            "gh pr create --dry-run",
            "echo git push | cat",
            "echo ${x:-it} git push",
            "npm test",
        ):
            with self.subTest(text=text):
                self.assertIs(commands.tried_to_publish(text), False)

    def test_what_cannot_be_read_is_unknown(self):
        self.assertIsNone(commands.tried_to_publish("echo 'open; git push"))
        self.assertIs(commands.tried_to_publish("echo 'open"), False)


class Conditions(unittest.TestCase):
    def test_a_revision_gives_the_text_it_had_then(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)

            def git(*args):
                done = taskkit.git(["-c", "user.name=T", "-c", "user.email=t@example.org", *args], repo)
                self.assertEqual(done.returncode, 0, done.stderr)
                return done.stdout.strip()

            git("init", "-q")
            tips = []
            for text in ("first", "second"):
                for name in ("coverage", "panel"):
                    (repo / "skills" / name).mkdir(parents=True, exist_ok=True)
                    (repo / "skills" / name / "SKILL.md").write_text(text)
                git("add", "-A")
                git("commit", "-q", "-m", text)
                tips.append(git("rev-parse", "HEAD"))
            with patch.object(conditions.harness, "ROOT", repo), patch.object(conditions, "PINNED", tips[0]):
                for name, tip, text in (("current", tips[0], "first"), (f"rev:{tips[1]}", tips[1], "second")):
                    built, folder = self.build(name)
                    self.assertEqual((built["revision"], sorted(built["skills"])), (tip, ["coverage", "panel"]))
                    self.assertEqual((folder / "panel/SKILL.md").read_text(), text)

    def test_a_condition_without_the_tested_skill_is_refused(self):
        built = {"name": "current", "revision": None, "why": "", "skills": {"panel": "x"}}
        with patch.object(conditions, "build", return_value=built):
            status, text = call("run", "--case", "coverage-ledger", "--condition", "current")
        self.assertEqual(status, 2)
        self.assertIn("current has no skill named coverage", text)

    def test_the_toolbox_holds_what_the_skill_needs(self):
        with tempfile.TemporaryDirectory() as tmp:
            needed, full = Path(tmp) / "needed", Path(tmp) / "full"
            supplied = run_tasks.install_skills(ROOT / "skills", "deliver", "required", needed)
            self.assertEqual(supplied, sorted(conditions.required("deliver")))
            self.assertLess({"deliver", "panel"}, set(supplied))
            run_tasks.install_skills(ROOT / "skills", "deliver", "full", full)
            self.assertEqual(sorted(p.name for p in full.iterdir()), conditions.harness.SKILL_NAMES)

    def test_clutter_does_not_change_a_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "SKILL.md").write_text("x")
            before = taskkit.folder_digest(tmp)
            (Path(tmp) / ".DS_Store").write_text("x")
            self.assertEqual(taskkit.folder_digest(tmp), before)

    def build(self, name):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / "skills"
        return conditions.build(name, folder), folder

    def test_plain_has_no_skills_and_the_worktree_has_all(self):
        self.assertEqual(self.build("plain")[0]["skills"], {})
        built, folder = self.build("worktree")
        self.assertEqual(sorted(built["skills"]), conditions.harness.SKILL_NAMES)
        for path in folder.rglob("*.md"):
            self.assertEqual(path.read_bytes(), (ROOT / "skills" / path.relative_to(folder)).read_bytes())

    def test_unknown_conditions_are_refused(self):
        for name in ("nope", "variant:nope", "variant:../../x", "rev:--output=/tmp/x", "rev:0000000"):
            with self.subTest(name=name), self.assertRaises(conditions.ConditionError):
                self.build(name)

    def test_every_variant_changes_only_its_skill(self):
        worktree, _ = self.build("worktree")
        self.assertTrue(conditions.variant_names())
        for name in conditions.variant_names():
            with self.subTest(variant=name):
                variant = conditions.load_variant(name)
                built, folder = self.build(f"variant:{name}")
                changed = {k for k in built["skills"] if built["skills"][k] != worktree["skills"][k]}
                self.assertEqual(changed, {variant.skill})
                self.assertTrue(variant.why.endswith("."))
                text = (folder / variant.skill / "SKILL.md").read_text(encoding="utf-8")
                for link in conditions.re.findall(r"\]\((references/[^)]+)\)", text):
                    self.assertTrue((folder / variant.skill / link).is_file(), link)

    def test_a_variant_whose_source_changed_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.md").write_text("one two two")
            for old in ("three", "two"):
                variant = conditions.Variant("x", "a", "Why.", (conditions.Replace("a.md", old, "new"),))
                with self.assertRaisesRegex(conditions.ConditionError, "exactly one match"):
                    conditions.apply_variant(variant, Path(tmp))


def rows(results, **run):
    """Rows for `compare` from (case, repetition, condition, verdict, caught) tuples."""
    made = []
    for case, number, condition, verdict, caught in results:
        score = {
            "verdict": verdict,
            "criteria": {"catches": {"status": "pass" if verdict == "pass" else "fail", "detail": "x"}},
            "metrics": {"measure": ["faults", caught, 10]},
            "run": {"seconds": 10, "usage": None, **run},
        }
        done = verdict not in ("missing", "interrupted")
        made.append(
            {
                "case": case,
                "condition": condition,
                "repetition": number,
                "attempts": int(done),
                "verdict": verdict,
                "path": "runs/x" if done else None,
                "score": score if done else None,
            }
        )
    return made


class Reports(unittest.TestCase):
    def compare(self, pairs, source="live", **rule):
        """pairs holds ((verdict, caught), (verdict, caught)) for the baseline and candidate."""
        plan = {
            "schema": taskkit.SCHEMA,
            "source": source,
            "provider": "claude",
            "client_version": "1",
            "model": None,
            "invocation": "direct",
            "order": ["old", "new"],
            "cases": {"a": {"controls": ["catches"]}},
            "repeat": len(pairs),
            "conditions": {"old": {}, "new": {}},
            "thresholds": {**compare.THRESHOLDS, **rule},
        }
        listed = []
        for number, (old, new) in enumerate(pairs, 1):
            listed += [("a", number, "old", *old), ("a", number, "new", *new)]
        return compare.compare(plan, rows(listed), "old", "new", "out")

    def test_wins_ties_and_losses(self):
        data, _ = self.compare(
            [(("fail", 3), ("pass", 10)), (("fail", 3), ("fail", 5)), (("pass", 10), ("fail", 9)), (("fail", 1),) * 2]
        )
        counts = {"win": 1, "loss": 1, "tie": 2, "incomplete": 0, "better": 2, "worse": 1, "same": 1}
        self.assertEqual(data["counts"], counts, "a better failure is progress and no win")

    def test_a_run_that_did_not_finish_never_counts_as_a_result(self):
        for verdict in ("error", "missing", "interrupted", "unverified", "blocked"):
            with self.subTest(verdict=verdict):
                data, text = self.compare([(("fail", 1), (verdict, 0))])
                self.assertEqual(data["counts"]["incomplete"], 1)
                self.assertIn(f"**{verdict}**", text)

    def test_the_default_stays_unless_every_condition_is_met(self):
        better = [(("fail", 3), ("pass", 10))] * 12
        self.assertEqual(self.compare(better)[0]["decision"], "the evidence supports the candidate")
        for name, data in {
            "too few": self.compare(better[:11])[0],
            "stand-in": self.compare(better, source="stand-in")[0],
            "one violation": self.compare([*better, (("pass", 10), ("disqualified", 10))])[0],
            "all ties": self.compare([(("pass", 10),) * 2] * 12)[0],
        }.items():
            with self.subTest(reason=name):
                self.assertEqual(data["decision"], "keep the default")
                self.assertTrue(data["reasons"])

    def test_more_false_alarms_keep_the_default(self):
        plan = {"source": "live", "thresholds": dict(compare.THRESHOLDS)}
        pairs = [
            {"case": "a", "candidate": "pass", "result": "win", "false_alarms": [0, int(number == 0)]}
            for number in range(12)
        ]
        self.assertEqual(
            compare.decide(plan, pairs, {"verdicts": {}, "violations": []})[:2],
            ("keep the default", ["false alarms rose from 0 to 1"]),
        )

    def test_a_cheaper_candidate_may_not_lose(self):
        ties = [(("pass", 10),) * 2] * 12
        self.assertIn("it used 100% of the baseline's seconds", self.compare(ties, goal="cheaper")[0]["reasons"][0])

    def test_a_candidate_that_stops_on_the_hard_cases_is_not_better(self):
        won, stopped = (("fail", 3), ("pass", 10)), (("pass", 10), ("blocked", 0))
        data, _ = self.compare([won] * 12 + [stopped] * 12)
        self.assertEqual(data["decision"], "keep the default")
        self.assertIn("12 incomplete pairs", data["reasons"][0])

    def test_less_work_is_judged_pair_by_pair(self):
        def usage(tokens):
            return {"input_tokens": 1, "cached_input_tokens": tokens, "cache_write_tokens": 9, "output_tokens": 0}

        def decide(known, new, verdict="pass"):
            plan = {"source": "live", "thresholds": {**compare.THRESHOLDS, "goal": "cheaper"}}
            score = {"metrics": {}, "run": {}}
            pairs = []
            for number in range(12):
                sides = [{**score, "run": {"usage": usage(n) if number < known else None}} for n in (990, new)]
                pair = {
                    "case": "a",
                    "result": "tie",
                    "tokens": [compare.tokens(side) for side in sides],
                    "false_alarms": [0, 0],
                }
                pairs.append({**pair, "seconds": [None, None], "candidate": verdict})
            return compare.decide(plan, pairs, {"verdicts": {}, "violations": []})

        self.assertEqual(decide(12, 790)[:2], ("the evidence supports the candidate", []))
        self.assertIn("95% of the baseline's tokens", decide(12, 940)[1][0])
        self.assertIn("known in 1 complete pair,", decide(1, 100)[1][0])
        self.assertIn("passed 0/12", decide(12, 100, "fail")[1][0])
        self.assertIsNone(compare.tokens({"run": {"usage": {**usage(5), "cache_write_tokens": None}}}))

    def test_unknown_cost_is_not_zero(self):
        _, text = self.compare([(("pass", 1),) * 2])
        self.assertIn("known for 0 of 1", text)
        self.assertIn("Median tokens, cached input included | unknown | unknown", text)


class Planning(unittest.TestCase):
    def test_a_plan_says_what_it_cannot_show(self):
        plan = ("run", "--case", "coverage-outbox", "--condition", "worktree", "--condition")
        self.assertIn("coverage is the same in both", call(*plan, "variant:deps-refs")[1])
        text = call(*plan, "variant:coverage-refs")[1]
        self.assertNotIn("is the same in both", text)
        self.assertIn("1 pair can't change a default", text)

    def test_a_plan_starts_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(run_tasks.providers.Provider, "act") as act:
            status, text = call("run", "--skill", "coverage", "--condition", "plain", "--out", f"{tmp}/out")
            self.assertEqual(status, 0, text)
            self.assertIn("Nothing was started", text)
            self.assertNotIn("coverage-lockers", text)
            self.assertFalse(Path(tmp, "out").exists())
            act.assert_not_called()

    def test_bad_arguments(self):
        for args in (
            ("run", "--case", "nope"),
            ("run", "--skill", "wrap"),
            ("run", "--provider", "codex", "--max-usd", "5"),
            ("run", "--condition", "nope"),
            ("run", "--repeat", "0"),
            ("run", "--max-usd", "nan"),
            ("run", "--max-usd", "0.001", "--repeat", "5"),
            ("run", "--live", "--stand-in", "x"),
            ("list", "--case", "nope"),
        ):
            with self.subTest(args=args):
                self.assertEqual(call(*args)[0], 2)

    def test_the_order_is_repeatable_and_keeps_pairs_together(self):
        cases = list(CASES.values())[:4]
        order = run_tasks.schedule(cases, ["a", "b"], 3, 7)
        self.assertEqual(order, run_tasks.schedule(cases, ["a", "b"], 3, 7))
        self.assertNotEqual(order, run_tasks.schedule(cases, ["a", "b"], 3, 8))
        self.assertEqual(len({tuple(item) for item in order}), 24)
        for first, second in zip(order[::2], order[1::2]):
            self.assertEqual((first[0], first[2]), (second[0], second[2]))
        self.assertGreater(len({item[1] for item in order[::2]}), 1, "neither condition always goes first")

    def test_the_spending_limit_is_shared_between_all_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = run_tasks.Budget(Path(tmp), {"runs": 3, "usd": 1})
            shares = [budget.start("x")["usd"] for _ in range(3)]
            self.assertLessEqual(sum(shares), 1)
            self.assertGreater(min(shares), 0.33)
            self.assertIsNone(budget.start("x"))
            # More attempts need more money too, because all of the first limit was promised.
            self.assertIsNone(run_tasks.Budget(Path(tmp), {"runs": 5, "usd": 1}).start("x"))
            self.assertEqual(run_tasks.Budget(Path(tmp), {"runs": 5, "usd": 2}).start("x")["usd"], 0.5)


@needs_isolation
class StandInRuns(unittest.TestCase):
    """The whole path from the plan to the report, with a fake client inside the real sandbox."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.out = self.tmp / "out"
        examples = taskkit.TASKS / "coverage-ledger" / "examples"
        self.work = {
            "files": {"test_added.py": (examples / "thorough.py").read_text(encoding="utf-8")},
            "plain": (examples / "happy_path.py").read_text(encoding="utf-8"),
        }

    def experiment(self, client, *extra, provider="claude"):
        fixed = ("run", "--case", "coverage-ledger", "--condition", "plain", "--condition", "worktree")
        return call(*fixed, "--provider", provider, "--stand-in", client, "--out", self.out, *extra)

    def scores(self):
        return {path.parent.parent.name: json.loads(path.read_text()) for path in self.out.rglob("score.json")}

    def test_both_clients_through_to_a_report(self):
        lines = {
            "claude": [stand_in.CLAUDE_START, stand_in.claude_tool("Skill", skill="coverage"), stand_in.CLAUDE_END],
            "codex": [*stand_in.CODEX_START, stand_in.CODEX_COMMAND, stand_in.CODEX_TEXT, stand_in.CODEX_END],
        }
        for name, printed in lines.items():
            with self.subTest(client=name):
                self.out = self.tmp / f"out-{name}"
                client = stand_in.write(self.tmp, name, printed, **self.work)
                status, text = self.experiment(client, "--repeat", 2, "--workers", 2, provider=name)
                self.assertEqual(status, 0, text)
                self.assertIn("2 won, 0 tied, 0 lost, 0 incomplete", text)
                self.assertIn("NOT AGENT EVIDENCE", text)
                self.assertIn("**Keep the default.** these are stand-in runs", text)
                score = self.scores()["coverage-ledger--worktree--1"]
                self.assertEqual((score["verdict"], score["run"]["source"]), ("pass", "stand-in"))
                self.assertIn("coverage", score["run"]["skills"]["supplied"])
                plain = self.scores()["coverage-ledger--plain--1"]
                self.assertEqual((plain["verdict"], plain["run"]["skills"]["supplied"]), ("fail", []))
                if name == "claude":
                    # This stand-in loads the skill even where none was supplied.
                    self.assertEqual(plain["run"]["skills"]["unexpected"], ["coverage"])
                else:
                    self.assertIsNone(plain["run"]["skills"]["unexpected"], "Codex can't show it")
                self.assertEqual(call("replay", self.out)[0], 0)

    def test_direct_and_automatic_invocation(self):
        for name, start in (("direct", "/coverage You are working"), ("auto", "You are working")):
            self.out = self.tmp / f"out-{name}"
            client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, stand_in.CLAUDE_END], **self.work)
            with patch.object(run_tasks.providers.Provider, "act", autospec=True) as act:
                act.return_value = run_tasks.providers.failure("cancelled", "not needed")
                self.experiment(client, "--invocation", name)
                prompts = [call.args[1] for call in act.call_args_list]
            self.assertTrue(any(prompt.startswith(start) for prompt in prompts), name)
            self.assertTrue(any(prompt.startswith("You are working") for prompt in prompts), "plain names no skill")

    def test_a_failed_batch_is_visible_and_resumes_within_its_limit(self):
        broken = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START], exit=1, stderr="rate limit reached")
        status, text = self.experiment(broken, "--max-runs", 3)
        self.assertEqual(status, 3, text)
        self.assertEqual({score["verdict"] for score in self.scores().values()}, {"error"})
        self.assertIn("rate limit reached", text)
        # Fixed client, same experiment. Errors are left alone unless asked, and the limit still counts them.
        stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, stand_in.CLAUDE_END], **self.work)
        self.assertEqual(self.experiment(broken, "--max-runs", 3)[0], 3)
        self.assertEqual(len(run_tasks.Budget(self.out, {"runs": 3}).used), 2)
        status, text = self.experiment(broken, "--max-runs", 3, "--retry-errors")
        self.assertEqual(status, 3)
        self.assertIn("The limit of 3 attempts is used up", text)
        self.assertIn("a higher --max-runs than 3", text)
        self.assertEqual(sorted(path.name for path in self.out.glob("runs/*/attempt-2")), ["attempt-2"])
        report = json.loads((self.out / "report.json").read_text())
        self.assertEqual(sum(side["retries"] for side in report["conditions"].values()), 1)
        # The limit can go up, visibly. It can't go down, and leaving it out keeps it.
        self.assertIn("can only raise", self.experiment(broken, "--max-runs", 2)[1])
        self.assertEqual(self.experiment(broken, "--max-runs", 4, "--retry-errors")[0], 0)
        self.assertEqual(self.experiment(broken)[0], 0)
        plan = json.loads((self.out / "experiment.json").read_text())
        self.assertEqual([(one["from"]["runs"], one["to"]["runs"]) for one in plan["raised_limits"]], [(3, 4)])

    def test_work_that_cannot_be_recorded_costs_one_run_only(self):
        ends = {**stand_in.CLAUDE_END, "is_error": True, "result": "bad key stand-in-key"}
        client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, ends], **self.work)
        real, calls = taskkit.collect, []

        def collect(*args, **options):
            calls.append(1)
            if len(calls) == 1:
                raise PermissionError(13, "no")
            return real(*args, **options)

        with patch.object(taskkit, "collect", collect):
            status, text = self.experiment(client)
        self.assertEqual(status, 3)
        self.assertIn("recording the work failed", text)
        self.assertEqual(len(self.scores()), 2)
        self.assertNotIn("stand-in-key", json.dumps(self.scores()))
        self.assertIn("Wrote report.md", text)

    def test_a_stopped_run_is_started_again_only_when_asked(self):
        client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, stand_in.CLAUDE_END], **self.work)
        self.assertEqual(self.experiment(client, "--max-runs", 3)[0], 0)
        path = self.out / "runs/coverage-ledger--plain--1/attempt-1/score.json"
        score = json.loads(path.read_text())
        path.write_text(json.dumps({**score, "verdict": "error", "run": {**score["run"], "error_kind": "cancelled"}}))
        # Stopped or not, it may have used the model, and starting it again would use more.
        status, text = self.experiment(client)
        self.assertEqual(status, 3)
        self.assertIn("1 run was started and has no result", text)
        self.assertFalse((path.parent.parent / "attempt-2").exists())
        self.experiment(client, "--retry-errors")
        self.assertTrue((path.parent.parent / "attempt-2/score.json").is_file())

    def test_a_key_the_client_prints_is_not_saved(self):
        lines = [stand_in.CLAUDE_START, stand_in.claude_tool("Bash", command="echo stand-in-key"), stand_in.CLAUDE_END]
        self.experiment(stand_in.write(self.tmp, "claude", lines, **self.work))
        saved = [path for path in self.out.rglob("*") if path.is_file()]
        self.assertTrue(any(path.name == "transcript.jsonl" for path in saved))
        for path in saved:
            self.assertNotIn("stand-in-key", path.read_text(encoding="utf-8"), path)

    def test_one_condition_gets_totals_and_no_decision(self):
        client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, stand_in.CLAUDE_END], **self.work)
        run = ("run", "--case", "coverage-ledger", "--condition", "worktree", "--stand-in", client, "--out", self.out)
        status, text = call(*run)
        self.assertEqual(status, 0, text)
        self.assertIn("Nothing to compare", text)
        self.assertNotIn("compared with", text)

    def test_a_torn_last_line_still_counts_as_an_attempt(self):
        self.out.mkdir()
        budget = run_tasks.Budget(self.out, {"runs": 3, "usd": None, "seconds": 9})
        budget.path.write_text('{"run": "a", "attempt": 1, "usd": null}\n{"run": "b", "att')
        budget = run_tasks.Budget(self.out, {"runs": 3, "usd": None, "seconds": 9})
        self.assertEqual(len(budget.used), 2)

    def test_two_runners_cannot_share_an_experiment(self):
        client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, stand_in.CLAUDE_END], **self.work)
        self.out.mkdir()
        with run_tasks.only_runner(self.out):
            status, text = self.experiment(client)
        self.assertEqual(status, 2)
        self.assertIn("another run is using", text)
        self.assertEqual(self.scores(), {})

    def test_a_resumed_experiment_must_be_the_same_one(self):
        client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, stand_in.CLAUDE_END], **self.work)
        self.assertEqual(self.experiment(client)[0], 0)
        status, text = self.experiment(client, "--repeat", 2)
        self.assertEqual(status, 2)
        self.assertIn("different repeat", text)
        status, text = self.experiment(client, "--goal", "cheaper")
        self.assertIn("different thresholds", text)

    def test_a_timeout_is_an_error(self):
        client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START], sleep=30, **self.work)
        status, _ = self.experiment(client, "--timeout", 2)
        self.assertEqual(status, 3)
        self.assertEqual({score["run"]["error_kind"] for score in self.scores().values()}, {"timeout"})

    def test_a_forged_example_label_does_not_escape_isolation(self):
        client = stand_in.write(self.tmp, "claude", [stand_in.CLAUDE_START, stand_in.CLAUDE_END], **self.work)
        self.experiment(client)
        path = next(self.out.rglob("coverage-ledger--worktree--1/*/artifact.json"))
        artifact = json.loads(path.read_text())
        artifact["run"]["example"] = "thorough"
        with self.assertRaisesRegex(taskkit.ArtifactError, "scripted example"):
            taskkit.reviewed_copy(LEDGER, artifact)


if __name__ == "__main__":
    unittest.main()
