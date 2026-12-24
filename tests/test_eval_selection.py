"""Check that every scenario can be selected, batched, resumed and run by either client."""

import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import harness
import providers
import run_scenarios
import run_tasks
import run_triggers
import stand_in
import workflow_inputs

EVERY = harness.all_scenarios()
CROSS = [pair for pair in EVERY if pair[1]["skill"] is None]


def ids(pairs):
    return sorted(case["id"] for _, case in pairs)


def call(module, *args):
    out = StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        try:
            code = module.main([str(arg) for arg in args])
        except SystemExit as error:
            code = error.code
    return code, out.getvalue()


class Selection(unittest.TestCase):
    def test_skills_and_cross_skill_batches_cover_everything_once(self):
        selected = []
        for name in harness.SKILL_NAMES:
            mine = [pair for pair in EVERY if pair[1]["skill"] == name]
            for number in (1, 2):
                selected += harness.take_batch(mine, number, 2)
        for number in (1, 2, 3):
            selected += harness.take_batch(CROSS, number, 3)
        self.assertTrue(CROSS)
        self.assertEqual(ids(selected), ids(EVERY))
        self.assertEqual(len(set(ids(selected))), len(selected))

    def test_the_command_line_makes_the_same_selection(self):
        listed = []
        for selection in [("--cross-skill", "--batch", "1/2"), ("--cross-skill", "--batch", "2/2")] + [
            ("--skill", name) for name in harness.SKILL_NAMES
        ]:
            code, text = call(run_scenarios, "--list", *selection)
            self.assertEqual(code, 0)
            listed += [line.split()[0] for line in text.splitlines()[:-1]]
        self.assertEqual(sorted(listed), ids(EVERY))

    def test_moving_rows_does_not_change_a_batch(self):
        def keys(pairs):
            return {harness.case_key(*pair) for pair in harness.take_batch(pairs, 2, 3)}

        moved = list(CROSS)
        random.Random(3).shuffle(moved)
        # A moved row also gets another id, which numbers the rows of its file.
        moved = [(intro, {**case, "id": f"moved-{number}"}) for number, (intro, case) in enumerate(moved)]
        self.assertEqual(keys(moved), keys(CROSS))

    def test_no_two_cases_say_the_same(self):
        self.assertEqual(len({harness.case_key(*pair) for pair in EVERY}), len(EVERY))

    def test_bad_selections_are_refused(self):
        for args in (
            ("--cross-skill", "--skill", "prune"),
            ("--skill", "workflows"),
            ("--cross-skill", "--case", "prune-1"),
            ("--batch", "0/2"),
            ("--batch", "3/2"),
            ("--batch", "half"),
            ("--case", "prune-1", "--batch", "2/2"),
            ("--cross-skill", "--max-cases", "5"),
            ("--max-calls", "0"),
        ):
            with self.subTest(args=args):
                self.assertEqual(call(run_scenarios, *args)[0], 2)

    def test_triggers_take_neither_codex_nor_cross_skill(self):
        code, text = call(run_triggers, "--provider", "codex")
        self.assertEqual(code, 2)
        self.assertIn("doesn't report which skill", text)
        self.assertEqual(call(run_triggers, "--cross-skill")[0], 2)

    def test_a_dry_run_starts_nothing(self):
        with patch.object(providers.Provider, "simulate") as simulate:
            code, text = call(run_scenarios, "--cross-skill", "--batch", "1/2", "--dry-run")
        self.assertEqual(code, 0)
        simulate.assert_not_called()
        self.assertIn("Nothing was started", text)

    def test_scenarios_can_test_a_variant(self):
        digests = set()
        for condition in ("worktree", "variant:deps-refs"):
            seen = {}

            def ask(prompt, project, provider, model, args, seen=seen):
                seen.update({path.name: path for path in project.rglob("npm-evidence.md")})
                raise harness.RunError("stop here")

            with tempfile.TemporaryDirectory() as tmp, patch.object(run_scenarios, "preflight"):
                Path(tmp, "out").mkdir()
                with patch.object(run_scenarios, "ask", side_effect=ask):
                    call(run_scenarios, "--skill", "deps", "--condition", condition, "--out", f"{tmp}/out")
                digests.add(json.loads(Path(tmp, "out/selection.json").read_text())["settings"]["skills"])
            self.assertEqual(bool(seen), condition != "worktree")
        self.assertEqual(len(digests), 2)
        for condition in ("plain", "variant:none"):
            self.assertEqual(call(run_scenarios, "--condition", condition, "--dry-run")[0], 2)

    def test_a_condition_without_the_tested_skill_is_refused(self):
        with patch.object(run_scenarios.conditions, "build", side_effect=lambda name, folder: folder.mkdir()):
            code, text = call(run_scenarios, "--skill", "deps", "--condition", "current", "--dry-run")
        self.assertEqual(code, 2)
        self.assertIn("current has no skill named deps", text)

    def test_the_export_keeps_its_group_for_cross_skill_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            call(run_scenarios, "--cross-skill", "--export", tmp)
            self.assertEqual([path.name for path in Path(tmp).iterdir()], ["workflows"])
            data = json.loads((Path(tmp) / "workflows/evals/evals.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(item["name"] for item in data["evals"]), ids(CROSS))


class Batches(unittest.TestCase):
    """Results of several batches, without running a client."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.calls = []
        for target, replacement in (("ask", self.ask),):
            patcher = patch.object(run_scenarios, target, side_effect=replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.fail_on = ()

    def ask(self, prompt, project, provider, model, args):
        args.calls.take()
        self.calls.append(prompt)
        if prompt.startswith("You grade"):
            count = prompt.split("Expectations:")[1].split("Reply with")[0].count("\n") - 2
            return json.dumps({"expectations": [{"text": "t", "passed": True, "evidence": "e"}] * count}), []
        if len(self.calls) in self.fail_on:
            raise harness.RunError("interrupted")
        return "I would.", []

    def run_batch(self, number, *extra):
        out = self.tmp / str(number)
        return call(run_scenarios, "--cross-skill", "--batch", f"{number}/2", "--no-baseline", "--out", out, *extra)

    def check(self, *numbers):
        return call(run_scenarios, "--cross-skill", "--check-batches", *[self.tmp / str(n) for n in numbers])

    def test_missing_and_repeated_batches_are_noticed(self):
        self.assertEqual([self.run_batch(1)[0], self.run_batch(2)[0]], [0, 0])
        code, text = self.check(1, 2)
        self.assertEqual(
            (code, text.strip()), (0, f"Complete: {len(CROSS)} cases, each in exactly one batch with a result.")
        )
        code, text = self.check(1)
        self.assertEqual(code, 1)
        self.assertEqual(text.count("in no batch"), len(harness.take_batch(CROSS, 2, 2)))
        self.assertIn("in both", self.check(1, 2, 2)[1])
        with patch.object(
            harness, "all_scenarios", return_value=[*EVERY, ("", {**CROSS[0][1], "prompt": "A new one."})]
        ):
            code, text = self.check(1, 2)
        self.assertEqual(code, 1)
        self.assertIn("made from a different selection", text)

    def test_batches_from_different_experiments_do_not_add_up(self):
        self.run_batch(1)
        self.run_batch(2, "--model", "another")
        code, text = self.check(1, 2)
        self.assertEqual(code, 1)
        self.assertIn("made with a different grader_model, model", text)

    def test_a_resume_runs_only_what_is_missing(self):
        self.fail_on = (2, 3)  # The first call is the preflight.
        self.assertEqual(self.run_batch(1, "--workers", 1)[0], harness.EXIT_UNFINISHED)
        self.assertIn("could not finish", self.check(1)[1])
        self.fail_on, before = (), len(self.calls)
        self.assertEqual(self.run_batch(1, "--workers", 1, "--resume")[0], 0)
        self.assertEqual(len(self.calls) - before, 1 + 2 * 2, "one preflight, then two cases with their grading")

    def test_an_interrupted_rerun_does_not_keep_older_results(self):
        self.run_batch(1, "--model", "old")
        with patch.object(harness, "run_pool", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_batch(1, "--model", "new")
        self.assertEqual(self.check(1)[0], 1)
        self.assertFalse((self.tmp / "1/benchmark.json").exists())
        before = len(self.calls)
        self.assertEqual(self.run_batch(1, "--model", "new", "--resume")[0], 0)
        self.assertEqual(len(self.calls) - before, 1 + 2 * len(harness.take_batch(CROSS, 1, 2)))

    def test_a_resume_with_other_settings_or_cases_is_refused(self):
        self.assertIn("nothing to resume", self.run_batch(1, "--resume")[1])
        self.run_batch(1)
        for extra, word in ((("--model", "x"), "model"), (("--max-calls", 500), "max_calls")):
            code, text = self.run_batch(1, "--resume", *extra)
            self.assertEqual(code, 2)
            self.assertIn(word, text)
        with patch.object(harness, "all_scenarios", return_value=[pair for pair in EVERY if pair != CROSS[0]]):
            self.assertIn("different", self.run_batch(1, "--resume")[1])

    def test_the_call_limit_outlives_a_resume(self):
        self.assertEqual(self.run_batch(1, "--max-calls", 6)[0], harness.EXIT_UNFINISHED)
        self.assertEqual(len(self.calls), 6)
        code, text = self.run_batch(1, "--max-calls", 6, "--resume")
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        self.assertIn("the limit of 6 model calls is used up", text)
        self.assertEqual(len(self.calls), 6)
        self.assertIn("max_calls", self.run_batch(1, "--max-calls", 5, "--resume")[1])
        self.assertEqual(self.run_batch(1, "--max-calls", 60, "--resume")[0], 0, "a resume may raise the limit")


class Providers(unittest.TestCase):
    def test_codex_runs_a_scenario_and_claude_grades_it(self):
        _intro, case = next(pair for pair in EVERY if pair[1]["id"] == "prune-1")
        grades = {"expectations": [{"text": "t", "passed": True, "evidence": "e"}] * len(case["expectations"])}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            log = str(tmp / "codex.log")
            text = stand_in.CODEX_TEXT
            codex = stand_in.write(tmp, "codex", [*stand_in.CODEX_START, text, stand_in.CODEX_END], log=log)
            claude = stand_in.write(tmp, "claude", [{**stand_in.CLAUDE_END, "result": json.dumps(grades)}])
            env = {"CODEX_BIN": codex, "CLAUDE_BIN": claude, "CODEX_API_KEY": "dummy", "GITHUB_TOKEN": "other"}
            with patch.dict(os.environ, env):
                args = ("--case", "prune-1", "--provider", "codex", "--grader-provider", "claude", "--out", tmp / "out")
                code, output = call(run_scenarios, *args)
            self.assertEqual(code, 0, output)
            calls = [json.loads(line) for line in Path(log).read_text().splitlines()]
            grading = json.loads((tmp / "out/prune-1/with_skill/grading.json").read_text())
        self.assertEqual(len(calls), 3, "a preflight, then with and without the skills")
        self.assertIsNone(grading["skills_loaded"], "Codex doesn't say, so it stays unknown")
        for item in calls:
            self.assertNotIn("GITHUB_TOKEN", item["env"])


class WorkflowInputs(unittest.TestCase):
    def check(self, **env):
        out = StringIO()
        with redirect_stdout(out):
            code = workflow_inputs.check({"HAS_CLAUDE_KEY": "true", "HAS_CODEX_KEY": "true", **env})
        return code, out.getvalue()

    def test_valid_choices(self):
        for env in (
            {},
            {"SUITE": "both", "SKILL": "prune"},
            {"SUITE": "scenarios", "CROSS_SKILL": "true", "BATCH": "2/2"},
            {"SUITE": "scenarios", "SKILL": "deliver", "PROVIDER": "codex", "GRADER_PROVIDER": "claude"},
            {"SUITE": "quality"},
            {"SUITE": "smoke"},
        ):
            with self.subTest(env=env):
                self.assertEqual(self.check(**env), (0, ""))

    def test_every_skill_fits_in_one_batch(self):
        for name in harness.SKILL_NAMES:
            self.assertEqual(self.check(SUITE="scenarios", SKILL=name)[0], 0, name)

    def test_invalid_choices_say_what_to_change(self):
        for env, words in (
            ({"SUITE": "scenarios"}, "Choose a skill or the cross-skill cases"),
            ({"SUITE": "scenarios", "SKILL": "workflows"}, "No skill named 'workflows'"),
            ({"SUITE": "scenarios", "CROSS_SKILL": "true"}, "need at least"),
            ({"SUITE": "scenarios", "CROSS_SKILL": "true", "SKILL": "prune"}, "not both"),
            ({"SUITE": "scenarios", "CROSS_SKILL": "true", "BATCH": "99/99"}, "is empty"),
            ({"SUITE": "scenarios", "SKILL": "prune", "BATCH": "2/1"}, "not a batch"),
            ({"SUITE": "triggers", "CROSS_SKILL": "true"}, "Cross-skill cases are scenarios"),
            ({"SUITE": "both", "SKILL": "prune", "PROVIDER": "codex"}, "doesn't report which skill"),
            ({"MODEL": "x; echo $KEY"}, "not a model name"),
            ({"MODEL": "--dangerous"}, "not a model name"),
            ({"RUNS": "1000"}, "1 to 10"),
            ({"PROVIDER": "other"}, "Choose a provider"),
            ({"MAX_USD": "5"}, "no spending limit"),
            ({"SUITE": "smoke", "PROVIDER": "codex"}, "claude only"),
            ({"SUITE": "smoke", "MAX_USD": "0"}, "above $0"),
            ({"SUITE": "smoke", "MAX_USD": "101"}, "up to $100"),
            ({"SUITE": "smoke", "MAX_USD": "lots"}, "not a number of dollars"),
            ({"SUITE": "tasks"}, "Choose a case or a skill"),
            ({"SUITE": "tasks", "CASE": "nope"}, "No task case matches"),
            ({"SUITE": "tasks", "CASE": "coverage-outbox", "SKILL": "panel"}, "No task case matches"),
            ({"SUITE": "tasks", "CASE": "coverage-outbox", "MAX_USD": "4"}, "Use more than $4"),
            ({"SUITE": "tasks", "CASE": "coverage-outbox", "REPEAT": "9"}, "18 attempts"),
            ({"SUITE": "tasks", "CASE": "coverage-outbox", "REPEAT": "8"}, "at least $52"),
            ({"SUITE": "tasks", "CASE": "coverage-outbox", "REPEAT": "0"}, "whole number"),
            ({"SUITE": "tasks", "CASE": "coverage-outbox", "CANDIDATE": "plain"}, "two different conditions"),
            ({"SUITE": "tasks", "AUTOMATIC": "true", "BASELINE": "current"}, "plain with worktree"),
            ({"SUITE": "smoke", "AUTOMATIC": "true"}, "Choose the tasks suite"),
            ({"SUITE": "smoke", "EFFORT": "high"}, "for the tasks suite"),
            ({"SUITE": "tasks", "CASE": "coverage-outbox", "EFFORT": "--live"}, "one of low"),
        ):
            with self.subTest(env=env):
                code, text = self.check(**env)
                self.assertEqual(code, 2)
                self.assertIn(words, text)

    def test_only_the_chosen_providers_need_a_key(self):
        env = {"SUITE": "scenarios", "SKILL": "prune", "PROVIDER": "codex"}
        self.assertEqual(self.check(**env, HAS_CLAUDE_KEY="false")[0], 0)
        code, text = self.check(**env, HAS_CODEX_KEY="false")
        self.assertEqual(code, 1)
        self.assertIn("CODEX_API_KEY", text)
        with tempfile.NamedTemporaryFile("r") as file:
            self.check(**env, GITHUB_OUTPUT=file.name)
            self.assertEqual(file.read(), "claude=false\ncodex=true\n")

    def test_the_worst_exit_code_wins(self):
        env = {"SUITE": "both", "SKILL": "prune"}
        for codes, expected in (((0, 0), 0), ((1, 0), 1), ((3, 1), 3), ((1, 3), 3), ((-9, 0), 1)):
            ended = patch.object(workflow_inputs.subprocess, "run", side_effect=[Mock(returncode=c) for c in codes])
            with self.subTest(codes=codes), ended, redirect_stdout(StringIO()):
                self.assertEqual(workflow_inputs.run(env), expected)

    def test_the_commands_parse(self):
        """Every command the workflow can build is one its runner accepts."""
        for env in (
            {"SUITE": "scenarios", "CROSS_SKILL": "true", "BATCH": "1/2", "MODEL": "m", "GRADER_MODEL": "g"},
            {"SUITE": "scenarios", "SKILL": "prune", "PROVIDER": "codex"},
        ):
            command = workflow_inputs.commands(workflow_inputs.read(env))["scenario"]
            self.assertEqual(call(run_scenarios, *command[1:], "--dry-run")[0], 0)

    def test_live_runs_keep_a_spending_limit(self):
        def limits(**env):
            found = workflow_inputs.commands(workflow_inputs.read(env))
            for command in found.values():
                self.assertIn("--live", command)
            return {name: command[command.index("--max-usd") + 1] for name, command in found.items()}

        self.assertEqual(limits(SUITE="smoke"), {"smoke": "4"})
        self.assertEqual(limits(SUITE="smoke", MAX_USD="0.5"), {"smoke": "0.5"})
        self.assertEqual(limits(SUITE="tasks", CASE="coverage-outbox"), {"smoke": "4", "task": "26"})
        self.assertEqual(limits(SUITE="tasks", SKILL="panel", MAX_USD="50.10"), {"smoke": "4", "task": "46.1"})

    def test_the_smoke_and_task_commands_parse(self):
        """Without --live they only print a plan."""
        env = {"SUITE": "tasks", "CASE": "coverage-outbox", "MODEL": "m", "CLAUDE_BIN": "no-such-client"}
        with patch.dict(os.environ, {"CLAUDE_BIN": "no-such-client"}):
            for name, command in workflow_inputs.commands(workflow_inputs.read(env)).items():
                code, *printed = call(run_tasks, *(part for part in command[1:] if part != "--live"))
                self.assertEqual(code, 0, name)
                self.assertIn("Nothing was started", "".join(map(str, printed)))

    def test_automatic_runs_the_preset_with_a_fixed_effort(self):
        env = {"SUITE": "tasks", "AUTOMATIC": "true", "REPEAT": "2", "EFFORT": "high"}
        command = workflow_inputs.commands(workflow_inputs.read(env))["task"]
        with patch.dict(os.environ, {"CLAUDE_BIN": "no-such-client"}):
            code, *printed = call(run_tasks, *(part for part in command[1:] if part != "--live"))
        text = "".join(map(str, printed))
        self.assertEqual(code, 0, text)
        self.assertIn("1 cases x 2 conditions x 2 = 4 runs", text)
        self.assertIn("names no skill", text)
        self.assertIn("every skill of a condition", text)
        self.assertEqual(command[command.index("--effort") + 1], "high")

    def test_a_wrong_condition_is_refused_before_anything_is_spent(self):
        env = {"PATH": os.environ["PATH"], "SUITE": "tasks", "CASE": "coverage-outbox", "HAS_CLAUDE_KEY": "true"}
        for candidate, expected in (("worktree", 0), ("variant:nope", 2), ("rev:0000000", 2), ("--live", 2)):
            with self.subTest(candidate=candidate), redirect_stdout(StringIO()):
                started = []

                def quietly(command, env, check, started=started):
                    started.append((command, env))
                    return subprocess.run(command, env=env, check=check, capture_output=True)

                with patch.object(workflow_inputs, "subprocess", Mock(run=quietly)):
                    self.assertEqual(workflow_inputs.check({**env, "CANDIDATE": candidate}), expected)
                (command, seen), *rest = started
                self.assertEqual(rest, [])
                self.assertNotIn("--live", command)
                self.assertNotIn("ANTHROPIC_API_KEY", seen)

    def test_the_findings_reach_the_page_of_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, page = Path(tmp), Path(tmp) / "page.md"
            (root / workflow_inputs.TASKS_OUT).mkdir(parents=True)
            (root / workflow_inputs.READINESS).write_text('{"tool-sandbox": "passed"}', encoding="utf-8")
            (root / workflow_inputs.TASKS_OUT / "report.md").write_text("# The comparison\n", encoding="utf-8")
            with patch.object(workflow_inputs.harness, "ROOT", root):
                workflow_inputs.summarize({"GITHUB_STEP_SUMMARY": str(page)})
            self.assertIn('"tool-sandbox": "passed"', page.read_text(encoding="utf-8"))
            self.assertIn("# The comparison", page.read_text(encoding="utf-8"))

    def test_the_workflow_keeps_transcripts_private(self):
        text = (ROOT / ".github/workflows/evals.yml").read_text(encoding="utf-8")
        self.assertIn("!evals-out/**/transcript*.jsonl", text)

    def test_the_workflow_gives_each_step_only_its_keys(self):
        text = (ROOT / ".github/workflows/evals.yml").read_text(encoding="utf-8")
        job, steps = text.split("    steps:\n")
        self.assertNotIn("secrets.", job, "a key for the whole job would reach the installs too")
        for step in steps.split("      - "):
            if "npm install" in step or "go install" in step or "actions/" in step:
                self.assertNotIn("secrets.", step)
        for name in (
            "SUITE",
            "SKILL",
            "CROSS_SKILL",
            "BATCH",
            "PROVIDER",
            "GRADER_PROVIDER",
            "MODEL",
            "RUNS",
            "MAX_USD",
            "AUTOMATIC",
            "EFFORT",
        ):
            self.assertIn(f"{name}: ${{{{ inputs.", job)
        self.assertNotIn("${{ inputs.", steps.replace("if: ${{ inputs.", ""))


if __name__ == "__main__":
    unittest.main()
