"""Keep the skill evals well formed, and check the eval runners against a stand-in Claude Code.

The evals themselves need Claude Code and an account, so CI does not run them. These
tests make sure every skill has enough cases to run, in the shapes the runners and
Anthropic's skill-creator expect.
"""

import io
import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))

import harness
import run_scenarios
import run_triggers

# Anthropic's best-practices checklist asks for at least three evaluations per skill.
MIN_CASES = 3
MIN_TRIGGERS = 3
MIN_NO_SKILL = 8


class ScenarioFiles(unittest.TestCase):
    def test_every_file_parses_into_cases(self):
        for path in harness.scenario_files():
            with self.subTest(file=path.name):
                intro, cases = harness.read_scenarios(path)
                self.assertTrue(intro, "start with an introduction that states the method")
                self.assertTrue(cases, "add a table of cases")
                for case in cases:
                    self.assertTrue(case["prompt"] and case["expected_output"], case["id"])
                    self.assertTrue(case["expectations"], case["id"])

    def test_every_skill_has_enough_cases(self):
        counts = {name: 0 for name in harness.SKILL_NAMES}
        for _, case in harness.all_scenarios():
            if case["skill"]:
                counts[case["skill"]] += 1
        short = {name: count for name, count in counts.items() if count < MIN_CASES}
        self.assertEqual(short, {}, f"each skill needs {MIN_CASES} scenario cases")

    def test_case_ids_are_unique(self):
        ids = [case["id"] for _, case in harness.all_scenarios()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_rows_split_into_expectations(self):
        expected = "Recommend the fix. Explain why `main` wins, cite both tickets, and stop."
        self.assertEqual(
            harness.split_expectations(expected),
            ["Recommend the fix.", "Explain why `main` wins, cite both tickets, and stop."],
        )

    def test_case_skill_follows_the_file_or_the_invocation(self):
        workflows = ROOT / "tests" / "workflows.md"
        self.assertEqual(harness.case_skill(workflows, "`deliver Fix issue 8, local only`. More."), "deliver")
        self.assertEqual(harness.case_skill(workflows, "Bare `prune` in an agent."), "prune")
        self.assertEqual(harness.case_skill(workflows, "Resume a local-only `deliver` run."), "deliver")
        self.assertIsNone(harness.case_skill(workflows, "A diff restricts bookable slots."))
        self.assertEqual(harness.case_skill(ROOT / "tests" / "triage.md", "Anything"), "triage")

    def test_export_matches_skill_creator_format(self):
        _, cases = harness.read_scenarios(ROOT / "tests" / "prune.md")
        data = harness.to_skill_creator_format("prune", cases)
        self.assertEqual(data["skill_name"], "prune")
        first = data["evals"][0]
        self.assertEqual(set(first), {"id", "name", "prompt", "expected_output", "files", "expectations"})
        self.assertEqual(first["id"], 1)


class TriggerQueries(unittest.TestCase):
    def setUp(self):
        self.queries = harness.load_triggers()

    def test_queries_name_real_skills(self):
        for item in self.queries:
            with self.subTest(query=item["query"]):
                self.assertLessEqual(set(item), {"query", "skill", "also"})
                self.assertIn(item["skill"], [*harness.SKILL_NAMES, None])
                for other in item.get("also", []):
                    self.assertIn(other, harness.SKILL_NAMES)
                    self.assertNotEqual(other, item["skill"])

    def test_queries_are_unique_and_do_not_name_their_skill(self):
        texts = [item["query"] for item in self.queries]
        self.assertEqual(len(texts), len(set(texts)))
        for item in self.queries:
            if item["skill"]:
                # A query that invokes its skill by name tests invocation, not the description.
                self.assertNotRegex(item["query"].lower(), rf"^[/$`]?{item['skill']}\b")

    def test_every_skill_has_positives_and_there_are_near_misses(self):
        sets = run_triggers.per_skill_sets(self.queries)
        for name, items in sets.items():
            with self.subTest(skill=name):
                positives = sum(item["should_trigger"] for item in items)
                self.assertGreaterEqual(positives, MIN_TRIGGERS)
                self.assertGreater(len(items) - positives, positives)
        self.assertGreaterEqual(sum(item["skill"] is None for item in self.queries), MIN_NO_SKILL)


class StreamParsing(unittest.TestCase):
    def assistant(self, *blocks):
        return {"type": "assistant", "message": {"content": list(blocks)}}

    def test_first_tool_call_decides(self):
        skill = {"type": "tool_use", "name": "Skill", "input": {"skill": "codepail:prune"}}
        read = {"type": "tool_use", "name": "Read", "input": {"file_path": "/p/.claude/skills/ci/SKILL.md"}}
        other = {"type": "tool_use", "name": "Grep", "input": {}}
        self.assertEqual(harness.first_skill([self.assistant(skill)]), "prune")
        self.assertEqual(harness.first_skill([self.assistant(read)]), "ci")
        self.assertIsNone(harness.first_skill([self.assistant(other), self.assistant(skill)]))
        self.assertIsNone(harness.first_skill([self.assistant({"type": "text", "text": "hi"}), {"type": "result"}]))

    def test_final_result_collects_loaded_skills(self):
        skill = {"type": "tool_use", "name": "Skill", "input": {"skill": "panel"}}
        events = [self.assistant(skill), self.assistant(skill), {"type": "result", "result": "Done."}]
        self.assertEqual(harness.final_result(events), ("Done.", ["panel"]))

    def test_json_reply_may_be_fenced(self):
        self.assertEqual(harness.parse_json_reply('```json\n{"a": 1}\n```'), {"a": 1})
        with self.assertRaises(ValueError):
            harness.parse_json_reply("no json here")


# A stand-in for `claude -p`: graders get passing grades, and every other prompt loads
# the prune skill when its project has skills installed.
FAKE_CLAUDE = textwrap.dedent(
    """\
    import json, os, re, sys
    prompt = sys.argv[sys.argv.index("-p") + 1]
    def emit(event):
        print(json.dumps(event), flush=True)
    if prompt.startswith("You grade"):
        listed = prompt.split("Expectations:")[1].split("Reply with")[0]
        count = len(re.findall(r"(?m)^\\d+\\. ", listed))
        items = [{"text": "t", "passed": True, "evidence": "e"} for _ in range(count)]
        emit({"type": "result", "result": json.dumps({"expectations": items})})
    elif os.path.isdir(".claude/skills/prune"):
        emit({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Skill", "input": {"skill": "prune"}}]}})
        emit({"type": "result", "result": "I would report the branches read-only."})
    else:
        emit({"type": "result", "result": "No skill."})
    """
)


class RunnersWithFakeClaude(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        script = self.tmp / "fake_claude.py"
        script.write_text(FAKE_CLAUDE, encoding="utf-8")
        launcher = self.tmp / "claude"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IEXEC)
        patcher = patch.dict(os.environ, {"CLAUDE_BIN": str(launcher)})
        patcher.start()
        self.addCleanup(patcher.stop)

    @unittest.skipIf(os.name == "nt", "the stand-in uses a shell launcher")
    def test_trigger_runner_scores_picks(self):
        out = self.tmp / "results.json"
        with redirect_stdout(io.StringIO()):
            code = run_triggers.main(["--skill", "prune", "--runs", "2", "--out", str(out)])
        self.assertEqual(code, 0)
        results = json.loads(out.read_text(encoding="utf-8"))["results"]
        self.assertTrue(results)
        self.assertTrue(all(row["picks"] == ["prune", "prune"] for row in results))

    @unittest.skipIf(os.name == "nt", "the stand-in uses a shell launcher")
    def test_trigger_runner_fails_wrong_picks(self):
        with redirect_stdout(io.StringIO()):
            code = run_triggers.main(["--skill", "ci", "--runs", "1"])
        self.assertEqual(code, 1)

    @unittest.skipIf(os.name == "nt", "the stand-in uses a shell launcher")
    def test_scenario_runner_writes_skill_creator_layout(self):
        out = self.tmp / "out"
        with redirect_stdout(io.StringIO()):
            code = run_scenarios.main(["--case", "prune-1", "--out", str(out)])
        self.assertEqual(code, 0)
        metadata = json.loads((out / "prune-1" / "eval_metadata.json").read_text(encoding="utf-8"))
        self.assertTrue(metadata["assertions"])
        for config, loaded in (("with_skill", ["prune"]), ("without_skill", [])):
            grading = json.loads((out / "prune-1" / config / "grading.json").read_text(encoding="utf-8"))
            self.assertEqual(grading["skills_loaded"], loaded)
            self.assertEqual(grading["summary"]["failed"], 0)
            self.assertEqual(set(grading["expectations"][0]), {"text", "passed", "evidence"})
            self.assertTrue((out / "prune-1" / config / "outputs" / "response.md").exists())
        self.assertIn("with_skill", json.loads((out / "benchmark.json").read_text(encoding="utf-8"))["totals"])

    def test_exports_write_per_skill_files(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run_triggers.main(["--export", str(self.tmp / "triggers")]), 0)
            self.assertEqual(run_scenarios.main(["--export", str(self.tmp / "scenarios")]), 0)
        self.assertEqual(len(list((self.tmp / "triggers").glob("*.json"))), len(harness.SKILL_NAMES))
        for name in harness.SKILL_NAMES:
            self.assertTrue((self.tmp / "scenarios" / name / "evals" / "evals.json").exists(), name)


if __name__ == "__main__":
    unittest.main()
