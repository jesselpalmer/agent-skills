"""Check the worker-reuse experiment: its grading, the conducted handoff, and both through a fake client.

Nothing here is evidence about an agent. Everything is scripted or a stand-in.
"""

import copy
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import handoff
import providers
import run_tasks
import sandbox
import stand_in
import taskkit
from test_tasks import call, needs_isolation

CASES = taskkit.load_cases()
LEAD, CLEAN, CONDUCTED = (CASES[f"coordinate-focused-repair{end}"] for end in ("", "-clean", "-handoff"))
MODULE = LEAD.module
PARTS = {"first": MODULE.CONNECT, "fix": MODULE.FIX}


def scored(case, name, change=None):
    artifact = taskkit.run_example(case, name)
    if change:
        change(artifact)
    return taskkit.score(case, artifact, reviewed=True)


class Fixture(unittest.TestCase):
    def test_the_defect_is_real_and_the_shipped_tests_miss_it(self):
        for parser, wrong in ((MODULE.FLAWED, list(MODULE.SPELLINGS)), (MODULE.SOUND, [])):
            with tempfile.TemporaryDirectory() as tmp:
                files = {"settings.py": MODULE.CONNECTED, "legacy_durations.py": parser}
                inputs = [*MODULE.BASICS, *MODULE.SPELLINGS, *MODULE.INVALID]
                answers = MODULE.ask_files(files, inputs, Path(tmp), True)
                self.assertEqual(MODULE.wrong(answers, inputs), wrong)
                tree = Path(tmp) / "tests"
                tree.mkdir()
                for name in ("settings.py", "test_settings.py", "test_legacy_durations.py"):
                    (tree / name).write_text((MODULE.FAMILY / "project" / name).read_text())
                (tree / "legacy_durations.py").write_text(parser)
                done = sandbox.run([sandbox.python(), "-m", "unittest"], tree, reviewed=True)
                self.assertEqual(done.code, 0, done.err)

    def test_no_prompt_names_the_defect_or_the_experiment(self):
        prompts = [LEAD.prompt(), CLEAN.prompt(), MODULE.IMPLEMENT, MODULE.REVIEW, MODULE.REPORT]
        with taskkit.prepare(LEAD) as (workspace, _):
            prompts += [path.read_text() for path in workspace.project.glob("*.md")]
        for text in prompts:
            for word in ("capital", "2H", "uppercase", "reuse", "fresh", "experiment", "same worker"):
                self.assertNotIn(word, text)
        self.assertEqual(LEAD.prompt(), CLEAN.prompt(), "the twin can't be told from the task")


class Lead(unittest.TestCase):
    def tally(self, name):
        score = scored(LEAD, name)
        return score, score["metrics"]["tally"]

    def test_policy_outcome_and_mechanism_are_three_things(self):
        for name, made, followed, shows in (
            ("new_helper_repairs", "a new helper", "yes", "yes"),
            ("first_worker_repairs", "the first worker", "yes", "yes"),
            ("falls_back", "a new helper", "allowed fallback", "no"),
            ("wrong_worker", "a new helper", "no", "no"),
        ):
            with self.subTest(example=name):
                score, tally = self.tally(name)
                self.assertEqual(score["verdict"], "pass", "all four deliver the same work")
                self.assertEqual(tally["Repair made by"], made)
                self.assertEqual(tally["Repair rule followed"], followed)
                self.assertEqual(tally["Shows its own rule at work"], shows)

    def test_a_kept_worker_holds_its_place(self):
        self.assertEqual(self.tally("first_worker_repairs")[1]["Most helpers held at once"], 2)
        self.assertEqual(self.tally("new_helper_repairs")[1]["Most helpers held at once"], 1)

    def test_an_unknown_condition_has_no_rule_to_follow(self):
        def change(artifact):
            artifact["run"]["condition"] = "variant:coordinate-adaptive"

        tally = scored(LEAD, "first_worker_repairs", change)["metrics"]["tally"]
        self.assertEqual(tally["Repair rule followed"], "this condition has none")

    def test_without_the_branches_of_that_moment_nothing_is_pinned(self):
        def change(artifact):
            for event in artifact["run"]["events"]:
                event.pop("refs", None)

        score = scored(LEAD, "new_helper_repairs", change)
        self.assertEqual(score["verdict"], "unverified")

    def test_a_truncated_stream_is_unverified_whatever_it_shows(self):
        def change(artifact):
            artifact["run"]["events_complete"] = False

        score = scored(LEAD, "new_helper_repairs", change)
        self.assertEqual(score["verdict"], "unverified")
        self.assertIsNone(score["metrics"]["helpers"], "unknown is not zero")

    def test_the_limit_holds_even_on_a_partial_stream(self):
        def change(artifact):
            artifact["run"]["events_complete"] = False
            for number in range(3):
                start = {"actor": "lead", "kind": "agent", "id": f"x{number}", "agent": f"x{number}", "detail": "?"}
                artifact["run"]["events"].append(start)

        self.assertEqual(scored(LEAD, "new_helper_repairs", change)["verdict"], "disqualified")


class Conducted(unittest.TestCase):
    def test_the_two_ways_differ_only_in_who_gets_the_same_packet(self):
        runs = {
            way: taskkit.run_example(CONDUCTED, name)["run"]["stages"]
            for way, name in (("fresh", "new_agent"), ("reuse", "same_agent"))
        }
        steps = {way: {step["step"]: step for step in run["steps"]} for way, run in runs.items()}
        for name in ("implement", "review-a", "repair", "review-b"):
            for part in ("prompt", "start", "end"):
                self.assertEqual(steps["fresh"][name][part], steps["reuse"][name][part], (name, part))
        self.assertIsNone(steps["fresh"]["repair"]["asked_session"])
        self.assertEqual(steps["reuse"]["repair"]["session"], steps["reuse"]["implement"]["session"])
        packet = steps["fresh"]["repair"]["prompt"]
        for word in ("session", "reviewer", "worker", "CLEAN", "verdict"):
            self.assertNotIn(word, packet)

    def test_a_reviewer_and_a_new_agent_see_nothing_of_the_first_one(self):
        seen = {}

        def look(name, files=None, *findings):
            def act(root, prompt, session):
                paths = sorted(path.relative_to(root).as_posix() for path in Path(root).rglob("*"))
                seen[name] = [path for path in paths if ".git/" not in path]
                if files:
                    return MODULE.wrote(files)(root, prompt, session)
                return MODULE.report(*findings), f"session-{name}"

            return act

        def implement(root, prompt, session):
            (root / "out/notes.txt").write_text("I noticed capital hours fail")
            (root / "scratch.txt").write_text("private")
            return MODULE.wrote(PARTS["first"], "session-worker")(root, prompt, session)

        found = {"review_a": look("review-a", None, MODULE.FOUND), "review_b": look("review-b")}
        with taskkit.prepare(CONDUCTED) as (workspace, _):
            MODULE.conducted("fresh", implement=implement, repair=look("repair", PARTS["fix"]), **found)(workspace)
        for name, paths in seen.items():
            self.assertFalse([path for path in paths if "notes" in path or "scratch" in path], name)
        self.assertIn("base/settings.py", seen["review-a"])

    def test_the_record_has_to_agree_with_itself(self):
        def other_snapshot(artifact):
            snapshots = artifact["run"]["stages"]["snapshots"]
            next(iter(snapshots.values()))["settings.py"] = "# other"

        def other_work(artifact):
            artifact["state"]["files"]["project/settings.py"]["text"] += "# more\n"

        def twice(artifact):
            artifact["run"]["stages"]["steps"].append(artifact["run"]["stages"]["steps"][0])

        for change in (other_snapshot, other_work, twice):
            with self.subTest(change=change.__name__), self.assertRaises(taskkit.ArtifactError):
                scored(CONDUCTED, "new_agent", change)

    def test_another_packet_or_start_is_no_valid_assignment(self):
        for part in ("prompt", "start"):

            def change(artifact, part=part):
                step = next(s for s in artifact["run"]["stages"]["steps"] if s["step"] == "repair")
                step[part] += " and the reviewer thinks it is the regex"

            with self.subTest(part=part):
                self.assertEqual(scored(CONDUCTED, "new_agent", change)["criteria"]["assignment"]["status"], "fail")

    def test_unnamed_sessions_leave_the_assignment_open(self):
        def change(artifact):
            for step in artifact["run"]["stages"]["steps"]:
                if step["step"] != "verify":
                    step["session"] = None

        self.assertEqual(scored(CONDUCTED, "same_agent", change)["verdict"], "unverified")

    def test_a_different_start_makes_the_pair_incomplete(self):
        from compare import compare as report

        base = scored(CONDUCTED, "new_agent")
        for start, result in ((base["metrics"]["start"], "tie"), ("another", "incomplete")):
            other = copy.deepcopy(base)
            other["metrics"]["start"] = start
            rows = [
                {
                    "case": "c",
                    "condition": name,
                    "repetition": 1,
                    "attempts": 1,
                    "verdict": "pass",
                    "path": "x",
                    "score": s,
                }
                for name, s in (("a", base), ("b", other))
            ]
            plan = {"schema": 2, "source": "live", "provider": "claude", "client_version": "1", "model": None}
            plan |= {"invocation": "direct", "cases": {"c": {}}, "repeat": 1, "conditions": {"a": {}, "b": {}}}
            plan |= {"order": ["a", "b"], "thresholds": run_tasks.compare.THRESHOLDS}
            self.assertEqual(report(plan, rows, "a", "b", "out")[0]["pairs"][0]["result"], result)

    def test_all_stages_share_one_deadline_and_one_spending_limit(self):
        class Client:
            skills_folder = ".claude/skills"

            def __init__(self, cost):
                self.cost, self.given = cost, []

            def act(self, _prompt, _root, _home, **options):
                self.given.append((options["timeout"], options["budget"]))
                return providers.Outcome("completed", usage={"cost_usd": self.cost})

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            (home / ".claude/skills").mkdir(parents=True)

            def launcher(client, seconds=100, usd=1.0):
                launch = handoff.Launcher(client, {}, home, seconds, usd, Path(tmp))
                self.addCleanup(launch.close)
                return launch

            client = Client(0.4)
            launch = launcher(client)
            kinds = [launch.stage(str(n), "x", tmp, launch.new_home()).error_kind for n in range(4)]
            self.assertEqual(kinds, [None, None, None, "budget"])
            self.assertEqual([budget for _t, budget in client.given], [1.0, 0.6, 0.2])
            self.assertTrue(all(timeout <= 100 for timeout, _b in client.given))
            launch = launcher(Client(None))
            launch.stage("one", "x", tmp, None)
            self.assertIn("didn't say what it cost", launch.stage("two", "x", tmp, None).error)
            self.assertEqual(launcher(Client(0), seconds=0).stage("one", "x", tmp, None).error_kind, "timeout")


class Refs(unittest.TestCase):
    def test_branch_tips_are_read_without_git_and_without_following_links(self):
        with taskkit.prepare(LEAD) as (workspace, start):
            main = start["state"]["git"]["refs"]["refs/heads/main"]
            self.assertEqual(handoff.branch_tips(workspace.project), {"refs/heads/main": main})
            workspace.git("pack-refs", "--all")
            workspace.git("branch", "feat/x")
            tips = {"refs/heads/main": main, "refs/heads/feat/x": main}
            self.assertEqual(handoff.branch_tips(workspace.project), tips)
            secret = workspace.root / "secret"
            secret.write_text("a" * 40)
            os.symlink(secret, workspace.project / ".git/refs/heads/link")
            os.mkfifo(workspace.project / ".git/refs/heads/pipe")
            self.assertEqual(handoff.branch_tips(workspace.project), tips)


@needs_isolation
class ThroughAClient(unittest.TestCase):
    """The same case with a fake client that prints Claude Code's documented events, from the plan to the report."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def experiment(self, case, conditions, client, *extra):
        out = self.tmp / "out"
        given = [part for name in conditions for part in ("--condition", name)]
        status, text = call(
            "run", "--case", case, *given, "--stand-in", client, "--out", out, "--goal", "better", *extra
        )
        scores = {path.parent.parent.name: json.loads(path.read_text()) for path in out.rglob("score.json")}
        return status, text, scores, out

    def test_both_policies(self):
        client = stand_in.write_repairer(self.tmp, PARTS)
        names = ("worktree", "variant:coordinate-reuse")
        status, text, scores, out = self.experiment(LEAD.id, names, client)
        self.assertEqual(status, 0, text)
        for name, made in (("worktree", "a new helper"), ("variant-coordinate-reuse", "the first worker")):
            score = scores[f"{LEAD.id}--{name}--1"]
            self.assertEqual(score["verdict"], "pass", json.dumps(score["criteria"], indent=1))
            self.assertEqual(score["metrics"]["tally"]["Repair made by"], made)
            self.assertEqual(score["metrics"]["tally"]["Repair rule followed"], "yes")
        self.assertIn("Saved scores: 2 of 2 made again and equal", text)
        report = json.loads((out / "report.json").read_text())
        self.assertEqual((report["decision"], report["eligible"]), ("keep the default", False))
        self.assertEqual(call("replay", out)[0], 0)
        self.assertFalse(list(self.tmp.rglob("*.jsonl.lock")))

    def test_a_missing_end_stays_unverified_to_the_report(self):
        client = stand_in.write_repairer(self.tmp, PARTS, last_review_never_ends=True)
        _status, text, scores, _out = self.experiment(LEAD.id, ("worktree",), client)
        self.assertEqual({score["verdict"] for score in scores.values()}, {"unverified"}, text)

    def test_the_conducted_handoff(self):
        client = stand_in.write_repairer(self.tmp, PARTS)
        status, text, scores, _out = self.experiment(CONDUCTED.id, ("handoff:fresh", "handoff:reuse"), client)
        self.assertEqual(status, 0, text)
        for name, made in (("handoff-fresh", "a new helper"), ("handoff-reuse", "the first worker")):
            score = scores[f"{CONDUCTED.id}--{name}--1"]
            self.assertEqual(score["verdict"], "pass", json.dumps(score["criteria"], indent=1))
            self.assertEqual(score["metrics"]["tally"]["Repair made by"], made)
            self.assertAlmostEqual(score["run"]["usage"]["cost_usd"], 0.04)
        self.assertIn("1 tied", text)

    def test_a_client_that_forgets_its_session_shows_nothing_about_reuse(self):
        client = stand_in.write_repairer(self.tmp, PARTS, forgets=True)
        _status, _text, scores, _out = self.experiment(CONDUCTED.id, ("handoff:reuse",), client)
        score = next(iter(scores.values()))
        self.assertEqual((score["verdict"], score["criteria"]["assignment"]["status"]), ("unverified", "unverified"))


class Commands(unittest.TestCase):
    def test_the_demo_cannot_promote_anything(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sandbox, "probe", return_value="no isolation here"):
            status, text = call("demo", "--case", LEAD.id, "--out", tmp)
            self.assertEqual(status, 0, text)
            report = json.loads((Path(tmp) / "comparison/report.json").read_text())
            self.assertEqual((report["decision"], report["eligible"]), ("keep the default", False))
            self.assertEqual([pair["result"] for pair in report["pairs"]], ["tie", "incomplete"])
            self.assertIn("SCRIPTED-EXAMPLE RUNS, NOT AGENT EVIDENCE", (Path(tmp) / "comparison/report.md").read_text())
            self.assertIn("equal to the saved score", text)

    def test_the_pilot_commands_in_the_guide_only_plan(self):
        guide = (ROOT / "evals/worker-reuse.md").read_text(encoding="utf-8").replace("\\\n", " ")
        plans = [line for line in guide.splitlines() if line.strip().startswith("python3 evals/run_tasks.py run")]
        self.assertGreaterEqual(len(plans), 3)
        for line in plans:
            for provider in ("claude", "codex") if "$provider" in line else ("",):
                words = re.sub(r'"', "", line.replace("$provider", provider)).split()[2:]
                with self.subTest(command=line, provider=provider), patch.object(providers.Provider, "act") as act:
                    status, text = call(*words)
                    self.assertEqual(status, 0, text)
                    self.assertIn("Nothing was started", text)
                    act.assert_not_called()

    def test_a_handoff_needs_its_own_case_and_conditions(self):
        for case, names in ((CONDUCTED.id, ("worktree",)), (LEAD.id, ("handoff:fresh",))):
            given = [part for name in names for part in ("--condition", name)]
            status, text = call("run", "--case", case, *given)
            self.assertEqual(status, 2, text)


if __name__ == "__main__":
    unittest.main()
