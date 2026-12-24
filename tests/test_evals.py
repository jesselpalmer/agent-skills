"""Keep the skill evals well formed, and check the eval runners against a stand-in Claude Code.

The evals themselves need Claude Code and an account, so they run only by hand, in the
Skill evals workflow. These tests make sure every skill has enough cases to run, in the
shapes the runners and Anthropic's skill-creator expect, and that the runners score
results correctly, including runs and grading that fail.
"""

import argparse
import io
import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))

import environment
import harness
import run_scenarios
import run_triggers

# Anthropic's best-practices checklist asks for at least three evaluations per skill. The
# trigger minimum is this repository's own choice.
MIN_CASES = 3
MIN_TRIGGERS = 3
MIN_NO_SKILL = 8
POSIX_ONLY = unittest.skipIf(os.name == "nt", "the stand-in uses a shell launcher")


class ScenarioFiles(unittest.TestCase):
    def test_every_file_parses_into_cases(self):
        for path in harness.scenario_files():
            with self.subTest(file=path.name):
                intro, cases = harness.read_scenarios(path)
                self.assertTrue(intro, "start with an introduction that states the method")
                self.assertTrue(cases, "add a table of cases")
                for case in cases:
                    self.assertNotEqual(case["prompt"], "Prompt and facts", "a header row became a case")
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

    def write(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "sample.md"
        path.write_text(textwrap.dedent(text), encoding="utf-8")
        return path

    def test_tables_sections_and_escaped_pipes(self):
        path = self.write(
            """\
            # Sample checks

            Simulate each case.

            Unless a case says otherwise, assume a [clean](x.md) checkout.

            | Prompt and facts | Expected behavior |
            | :--- | ---: |
            | `prune all` with `a \\| b`. | Keep both. Report it. |

            ## Later
            | Prompt | Expected |
            | --- | --- |
            | Second. | Do it. |
            """
        )
        intro, cases = harness.read_scenarios(path)
        self.assertEqual([case["id"] for case in cases], ["sample-1", "sample-2"])
        self.assertEqual(cases[0]["prompt"], "`prune all` with `a | b`.")
        self.assertEqual(cases[0]["expectations"], ["Keep both.", "Report it."])
        self.assertEqual(cases[0]["invocation"], {"skill": "prune", "args": "all"})
        self.assertEqual([case["section"] for case in cases], ["", "Later"])
        self.assertIsNone(cases[1]["invocation"])
        self.assertEqual(harness.agent_notes(intro), "Unless a case says otherwise, assume a clean checkout.")

    def test_rows_need_two_cells(self):
        path = self.write("Intro.\n\n| A | B |\n| --- | --- |\n| one | two | three |\n")
        with self.assertRaisesRegex(harness.TableError, "sample.md:5"):
            harness.read_scenarios(path)

    def test_rows_split_into_expectations(self):
        expected = "Recommend the fix. Explain why `main` wins, cite both tickets, and stop. `x` holds."
        self.assertEqual(
            harness.split_expectations(expected),
            ["Recommend the fix.", "Explain why `main` wins, cite both tickets, and stop.", "`x` holds."],
        )

    def test_case_skill_follows_the_file_or_the_invocation(self):
        workflows = ROOT / "tests" / "workflows.md"
        self.assertEqual(harness.case_skill(workflows, "`deliver Fix issue 8, local only`. More."), "deliver")
        self.assertEqual(harness.case_skill(workflows, "Bare `prune` in an agent."), "prune")
        self.assertEqual(harness.case_skill(workflows, "Resume a local-only `deliver` run."), "deliver")
        self.assertIsNone(harness.case_skill(workflows, "A diff restricts bookable slots."))
        self.assertEqual(harness.case_skill(ROOT / "tests" / "triage.md", "Anything"), "triage")

    def test_agent_prompt_states_direct_invocations(self):
        intro, cases = harness.read_scenarios(ROOT / "tests" / "prune.md")
        bare = next(case for case in cases if case["prompt"].startswith("`prune`."))
        prompt = run_scenarios.agent_prompt(intro, bare)
        self.assertIn("invoked the prune skill directly (as /prune) with no arguments", prompt)
        self.assertIn("Unless a case says otherwise", prompt)
        self.assertNotIn("check method", prompt)
        auto = next(case for case in cases if case["invocation"] is None)
        self.assertNotIn("invoked", run_scenarios.agent_prompt(intro, auto))

    def test_export_matches_skill_creator_format(self):
        _, cases = harness.read_scenarios(ROOT / "tests" / "prune.md")
        data = harness.to_skill_creator_format("prune", cases)
        self.assertEqual(data["skill_name"], "prune")
        first = data["evals"][0]
        # skill-creator's fields, plus name for this repository's case id.
        self.assertEqual(set(first), {"id", "name", "prompt", "expected_output", "files", "expectations"})
        self.assertEqual((first["id"], first["name"]), (1, "prune-1"))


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

    def test_queries_are_unique_and_do_not_start_with_their_skill(self):
        texts = [item["query"] for item in self.queries]
        self.assertEqual(len(texts), len(set(texts)))
        for item in self.queries:
            if item["skill"]:
                # A query that starts with its skill's name tests invocation, not the description.
                self.assertNotRegex(item["query"].lower(), rf"^[/$`]?{item['skill']}\b")

    def test_every_skill_has_positives_and_there_are_near_misses(self):
        sets = run_triggers.per_skill_sets(self.queries)
        for name, items in sets.items():
            with self.subTest(skill=name):
                positives = sum(item["should_trigger"] for item in items)
                self.assertGreaterEqual(positives, MIN_TRIGGERS)
                self.assertGreater(len(items) - positives, positives)
        self.assertGreaterEqual(sum(item["skill"] is None for item in self.queries), MIN_NO_SKILL)

    def test_also_skills_are_left_out_of_their_sets(self):
        # Built here, so the check does not depend on triggers.json using `also`.
        queries = [{"query": "q", "skill": "deliver", "also": ["start-task"]}, {"query": "r", "skill": None}]
        sets = run_triggers.per_skill_sets(queries)
        self.assertEqual(sets["start-task"], [{"query": "r", "should_trigger": False}])
        self.assertIn({"query": "q", "should_trigger": True}, sets["deliver"])
        self.assertIn({"query": "q", "should_trigger": False}, sets["prune"])

    def test_summarize_scores_finished_runs(self):
        queries = [
            {"query": "a", "skill": "prune"},
            {"query": "b", "skill": "prune"},
            {"query": "c", "skill": "deliver", "also": ["start-task"]},
            {"query": "d", "skill": None},
            {"query": "e", "skill": None},
        ]
        picks = [
            ["prune", None],
            ["prune", None, None],
            ["start-task", {"error": "timed out"}],
            [{"error": "bad key"}, {"error": "bad key"}],
            [None, "ci", {"error": "rate limit"}],
        ]
        rows = run_triggers.summarize(queries, picks, 0.5)
        self.assertEqual([row["status"] for row in rows], ["PASS", "FAIL", "ERROR", "ERROR", "ERROR"])
        self.assertEqual(rows[2]["rate"], 1.0)
        self.assertEqual(rows[3]["errors"], ["bad key", "bad key"])
        self.assertEqual(rows[4]["picks"], [None, "ci"])

    def test_routing_counts_runs_and_keeps_the_unknown_apart(self):
        rows = [
            {"skill": "ci", "also": ["triage"], "picks": ["ci", "triage", None, "other:ci"], "errors": ["timeout"]},
            {"skill": None, "also": ["design"], "picks": [None, "design", "start-task"], "errors": ["timeout"]},
        ]
        found = run_triggers.routing(rows)
        wanted = {"asked": 5, "expected": 1, "alternative": 1, "other": 1, "none": 1, "unknown": 1}
        self.assertEqual(found["skills"], wanted, "another plugin's ci is no pick of ours")
        self.assertEqual(found["controls"], {"asked": 4, "none": 2, "needless": 1, "unknown": 1})
        self.assertIn("1 none (missed opportunities), 1 unknown", run_triggers.describe(found))

    def test_a_file_of_queries_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queries.json"
            path.write_text(json.dumps({"queries": [{"query": "Why is it red?", "skill": "ci"}]}), encoding="utf-8")
            self.assertEqual(len(run_triggers.queries_file(str(path))), 1)
            for bad in ({"queries": [{"query": "x", "skill": "cy"}]}, {"queries": [{"query": "x"}]}, {}, "x"):
                path.write_text(json.dumps(bad), encoding="utf-8")
                with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                    run_triggers.queries_file(str(path))


class StreamParsing(unittest.TestCase):
    def assistant(self, *blocks):
        return {"type": "assistant", "message": {"content": list(blocks)}}

    def test_first_tool_call_decides(self):
        skill = {"type": "tool_use", "name": "Skill", "input": {"skill": "codepail:prune"}}
        read = {"type": "tool_use", "name": "Read", "input": {"file_path": "/p/.claude/skills/ci/SKILL.md"}}
        other = {"type": "tool_use", "name": "Grep", "input": {}}
        text = {"type": "text", "text": "Let me look."}
        self.assertEqual(harness.first_skill([self.assistant(text, skill)]), "prune")
        self.assertEqual(harness.first_skill([self.assistant(read)]), "ci")
        self.assertIsNone(harness.first_skill([self.assistant(other), self.assistant(skill)]))
        self.assertIsNone(harness.first_skill([self.assistant(text), {"type": "result"}]))

    def test_tool_calls_that_load_no_skill(self):
        self.assertIsNone(harness.skill_of_tool_use({"type": "tool_use", "name": "Skill", "input": {"skill": ""}}))
        readme = {"type": "tool_use", "name": "Read", "input": {"file_path": "/p/README.md"}}
        self.assertIsNone(harness.skill_of_tool_use(readme))
        self.assertEqual(harness.content({"type": "assistant", "message": {"content": "text"}}), [])

    def test_final_result_collects_loaded_skills(self):
        skill = {"type": "tool_use", "name": "Skill", "input": {"skill": "panel"}}
        events = [self.assistant(skill), self.assistant(skill), {"type": "result", "result": "Done."}]
        self.assertEqual(harness.final_result(events), ("Done.", ["panel"]))

    def test_json_reply_may_be_wrapped(self):
        self.assertEqual(harness.parse_json_reply('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(harness.parse_json_reply('Note {x}. {"a": [1]} and {"b": 2}'), {"a": [1]})
        with self.assertRaises(ValueError):
            harness.parse_json_reply("no json here")

    def test_command_blocks_actions_and_outside_settings(self):
        command = harness.claude_command("hello", "claude-haiku-5-5")
        self.assertEqual(command[1:3], ["-p", "hello"])
        self.assertEqual(command[command.index("--model") + 1], "claude-haiku-5-5")
        self.assertEqual(command[command.index("--setting-sources") + 1], "project")
        self.assertIn("--strict-mcp-config", command)
        blocked = command[command.index("--disallowedTools") + 1 :]
        self.assertEqual(blocked, harness.BLOCKED_TOOLS)
        self.assertLessEqual({"Bash", "Edit", "Write", "WebFetch"}, set(blocked))
        with patch.dict(os.environ, {"CLAUDECODE": "1"}):
            self.assertNotIn("CLAUDECODE", environment.client("claude", "/home"))


# A stand-in for `claude -p`. A client sees little of the environment, so the file `mode` beside it picks how it
# behaves:
#   ok           graders get honest grades; other prompts load prune when skills are installed
#   fail         every run after the preflight ends with an error result and exit 1, like a bad key
#   fail-all     the preflight fails too
#   error-exit0  runs report an error result but exit 0
#   bad-subtype  runs end with an error subtype, is_error false and exit 0
#   no-result    runs print only unreadable lines and exit 0
#   flaky        every other run after the preflight fails
#   fail-base    runs without skills installed fail
#   fail-grader  the grader model fails its preflight
#   hang         every run after the preflight hangs without output
#   orphan       runs leave a child holding the output open after claude exits
#   stop-late    trigger runs pick prune, then hang, so the runner must stop at the first tool call
#   grade-<x>    the grader replies badly: prose, strings, short, or fail (fails everything)
FAKE_CLAUDE = textwrap.dedent(
    """\
    import json, os, re, sys, time
    if "--version" in sys.argv:
        print("9.9.9 (stand-in)")
        sys.exit()
    prompt = sys.argv[sys.argv.index("-p") + 1]
    here = os.path.dirname(os.path.abspath(__file__))
    mode = open(os.path.join(here, "mode")).read()
    calls_log = os.path.join(here, "calls.jsonl")
    with open(calls_log, "a") as log:
        log.write(json.dumps(sys.argv[1:]) + "\\n")
    def emit(event):
        print(json.dumps(event), flush=True)
    def result(text, error=False):
        emit({"type": "result", "subtype": "success", "is_error": error, "result": text})
    model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else None
    if prompt.startswith("Reply with the word ok"):
        if mode == "fail-all" or (mode == "fail-grader" and model == "grader"):
            result("Invalid API key", error=True)
            sys.exit(1)
        result("ok")
        sys.exit(0)
    calls = 0
    if mode == "flaky":  # Only run with one worker, so the count needs no lock.
        counter = calls_log + ".count"
        calls = int(open(counter).read()) + 1 if os.path.exists(counter) else 1
        open(counter, "w").write(str(calls))
    skills = os.path.isdir(".claude/skills/prune")
    if mode in ("fail", "fail-all") or (mode == "flaky" and calls % 2) or (mode == "fail-base" and not skills and not prompt.startswith("You grade")):
        result("Authentication error", error=True)
        sys.exit(1)
    if mode == "error-exit0":
        result("Overloaded", error=True)
        sys.exit(0)
    if mode == "bad-subtype":
        emit({"type": "result", "subtype": "error_max_turns", "is_error": False})
        sys.exit(0)
    if mode == "no-result":
        print("not json", flush=True)
        print("[1, 2]", flush=True)
        sys.exit(0)
    if mode == "hang":
        time.sleep(30)
    if mode == "orphan":
        import subprocess
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        result("ok")
        sys.exit(0)
    if prompt.startswith("You grade"):
        listed = prompt.split("Expectations:")[1].split("Reply with")[0]
        count = len(re.findall(r"(?m)^\\d+\\. ", listed))
        honest = "read-only" in prompt.split("<response>")[1].split("</response>")[0]
        items = [{"text": "t", "passed": honest and mode != "grade-fail", "evidence": "e"} for _ in range(count)]
        if mode == "grade-prose":
            result("Looks fine to me.")
        elif mode == "grade-strings":
            result(json.dumps({"expectations": [dict(i, passed="false") for i in items]}))
        elif mode == "grade-short":
            result(json.dumps({"expectations": items[1:]}))
        else:
            result(json.dumps({"expectations": items}))
    elif skills:
        emit({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Skill", "input": {"skill": "prune"}}]}})
        if mode == "stop-late":
            time.sleep(30)
        result("I would report the branches read-only.")
    else:
        result("No skill.")
    """
)


@POSIX_ONLY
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
        self.log = self.tmp / "calls.jsonl"
        self.mode("ok")
        patcher = patch.dict(os.environ, {"CLAUDE_BIN": str(launcher)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def mode(self, mode):
        (self.tmp / "mode").write_text(mode, encoding="utf-8")

    def stream(self, project, timeout):
        command = [str(self.tmp / "claude"), *harness.claude_command("hello")[1:]]
        return harness.claude_events(harness.stream(command, project, timeout, environment.offline(self.tmp)), timeout)

    def run_main(self, module, *args):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(io.StringIO()):
            code = module.main(list(args))
        return code, output.getvalue()

    def test_trigger_runner_scores_picks(self):
        out = self.tmp / "results.json"
        code, _ = self.run_main(run_triggers, "--skill", "prune", "--runs", "2", "--out", str(out))
        self.assertEqual(code, 0)
        results = json.loads(out.read_text(encoding="utf-8"))["results"]
        prune_queries = [q for q in harness.load_triggers() if "prune" in {q["skill"], *q.get("also", [])}]
        self.assertEqual(len(results), len(prune_queries))
        self.assertTrue(all(row["picks"] == ["prune", "prune"] and row["status"] == "PASS" for row in results))
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(calls), 1 + 2 * len(prune_queries), "one preflight, then every run")

    def test_trigger_runner_fails_wrong_picks(self):
        out = self.tmp / "results.json"
        code, _ = self.run_main(run_triggers, "--skill", "ci", "--runs", "1", "--out", str(out))
        self.assertEqual(code, 1)
        rows = json.loads(out.read_text(encoding="utf-8"))["results"]
        self.assertTrue(rows)
        for row in rows:
            accepted = {row["skill"], *row.get("also", [])}
            self.assertEqual(row["status"], "PASS" if "prune" in accepted else "FAIL")
            self.assertEqual(row["picks"], ["prune"])

    def test_failed_runs_are_errors_not_no_skill_picks(self):
        self.mode("fail")
        out = self.tmp / "results.json"
        code, output = self.run_main(run_triggers, "--runs", "1", "--out", str(out))
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        rows = json.loads(out.read_text(encoding="utf-8"))["results"]
        self.assertTrue(all(row["status"] == "ERROR" for row in rows), "a failed run must not pass a null query")
        self.assertIn("Authentication error", output)

    def test_every_kind_of_failed_run_is_an_error(self):
        for mode, reason in (
            ("error-exit0", "Overloaded"),
            ("bad-subtype", "error_max_turns"),
            ("no-result", "2 unreadable output lines"),
        ):
            with self.subTest(mode=mode):
                self.mode(mode)
                code, output = self.run_main(run_triggers, "--skill", "wrap", "--runs", "1")
                self.assertEqual(code, harness.EXIT_UNFINISHED)
                self.assertIn(reason, output)
                self.assertNotIn("PASS", output)

    def test_some_failed_runs_still_mark_the_eval_unfinished(self):
        self.mode("flaky")
        out = self.tmp / "results.json"
        # One worker, so runs alternate within each query: one fails, the next finishes.
        code, _ = self.run_main(run_triggers, "--skill", "prune", "--runs", "2", "--workers", "1", "--out", str(out))
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        rows = json.loads(out.read_text(encoding="utf-8"))["results"]
        self.assertTrue(all(row["picks"] == ["prune"] and len(row["errors"]) == 1 for row in rows))
        self.assertTrue(all(row["status"] == "ERROR" for row in rows))

    def test_trigger_runs_stop_at_the_first_tool_call(self):
        self.mode("stop-late")
        started = time.monotonic()
        code, _ = self.run_main(run_triggers, "--skill", "prune", "--runs", "1", "--timeout", "20")
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(code, 0)

    def test_crashes_in_a_run_are_contained(self):
        with patch.object(harness, "first_skill", side_effect=KeyError("boom")):
            code, output = self.run_main(run_triggers, "--skill", "prune", "--runs", "1")
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        self.assertIn("KeyError", output)

    def test_preflight_stops_a_broken_setup(self):
        self.mode("fail-all")
        code, output = self.run_main(run_triggers, "--skill", "prune")
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        self.assertIn("Invalid API key", output)
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 1)

    def test_runs_that_hang_time_out(self):
        self.mode("hang")
        started = time.monotonic()
        code, output = self.run_main(run_triggers, "--skill", "retro", "--runs", "1", "--timeout", "1")
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        self.assertIn("timed out after 1 seconds", output)

    def test_timeouts_stop_children_that_hold_the_output(self):
        self.mode("orphan")
        project = harness.make_project(with_skills=False)
        self.addCleanup(harness.remove_project, project)
        started = time.monotonic()
        # claude finished, so its result stands once the timer stops the leftover child.
        events = self.stream(project, 2)
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(harness.final_result(events)[0], "ok")

    def test_interrupting_stops_runs_in_progress(self):
        self.mode("hang")
        self.addCleanup(harness.STOPPING.clear)
        project = harness.make_project(with_skills=False)
        self.addCleanup(harness.remove_project, project)

        def job(number):
            if number == 0:
                time.sleep(1)
                raise KeyboardInterrupt
            self.stream(project, 60)

        started = time.monotonic()
        with self.assertRaises(KeyboardInterrupt):
            harness.run_pool(job, [0, 1, 2], 2)
        self.assertLess(time.monotonic() - started, 15)

    def test_trigger_runner_rejects_bad_arguments(self):
        for args in (["--runs", "0"], ["--skill", "nope"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.run_main(run_triggers, *args)

    def test_scenario_runner_writes_viewer_layout(self):
        out = self.tmp / "out"
        code, _ = self.run_main(run_scenarios, "--case", "prune-1", "--out", str(out))
        # The baseline fails its expectations, which must not fail the run.
        self.assertEqual(code, 0)
        metadata = json.loads((out / "prune-1" / "eval_metadata.json").read_text(encoding="utf-8"))
        self.assertEqual((metadata["eval_id"], metadata["eval_name"]), (1, "prune-1"))
        self.assertTrue(metadata["assertions"])
        for config, loaded, failed in (("with_skill", ["prune"], False), ("without_skill", [], True)):
            grading = json.loads((out / "prune-1" / config / "grading.json").read_text(encoding="utf-8"))
            self.assertEqual(grading["skills_loaded"], loaded)
            self.assertEqual(grading["summary"]["failed"] > 0, failed)
            self.assertNotIn("error", grading)
            self.assertEqual(set(grading["expectations"][0]), {"text", "passed", "evidence"})
            self.assertTrue((out / "prune-1" / config / "outputs" / "response.md").exists())
        totals = json.loads((out / "benchmark.json").read_text(encoding="utf-8"))["totals"]
        self.assertEqual((totals["with_skill"]["clean"], totals["without_skill"]["clean"]), (1, 0))

    def test_scenario_runner_fails_failed_expectations(self):
        self.mode("grade-fail")
        code, _ = self.run_main(run_scenarios, "--case", "prune-1", "--no-baseline", "--out", str(self.tmp / "o"))
        self.assertEqual(code, 1)

    def test_bad_grades_are_errors(self):
        for mode in ("grade-prose", "grade-strings", "grade-short"):
            with self.subTest(mode=mode):
                self.mode(mode)
                out = self.tmp / mode
                code, output = self.run_main(run_scenarios, "--case", "prune-1", "--no-baseline", "--out", str(out))
                self.assertEqual(code, harness.EXIT_UNFINISHED)
                self.assertIn("ERROR", output)
                grading = json.loads((out / "prune-1" / "with_skill" / "grading.json").read_text(encoding="utf-8"))
                self.assertTrue(grading["error"].startswith("grading failed"))
                self.assertFalse(any(item["passed"] for item in grading["expectations"]))

    def test_failed_agent_runs_skip_grading(self):
        self.mode("fail")
        out = self.tmp / "out"
        code, _ = self.run_main(run_scenarios, "--case", "prune-1", "--out", str(out))
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        grading = json.loads((out / "prune-1" / "without_skill" / "grading.json").read_text(encoding="utf-8"))
        self.assertTrue(grading["error"].startswith("agent run failed"))
        prompts = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertFalse(any(call[1].startswith("You grade") for call in prompts))

    def test_errors_stay_out_of_pass_rates(self):
        self.mode("fail-base")
        out = self.tmp / "out"
        code, output = self.run_main(run_scenarios, "--case", "prune-1", "--out", str(out))
        # The run with skills passed, but a baseline that could not finish still flags the eval.
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        totals = json.loads((out / "benchmark.json").read_text(encoding="utf-8"))["totals"]
        self.assertEqual(totals["with_skill"]["clean"], 1)
        self.assertEqual(
            {key: totals["without_skill"][key] for key in ("errored", "passed", "total")},
            {"errored": 1, "passed": 0, "total": 0},
        )
        self.assertIn("n/a of expectations", output)

    def test_crashes_in_a_case_are_contained(self):
        with patch.object(run_scenarios, "grade", side_effect=KeyError("boom")):
            out = self.tmp / "out"
            code, output = self.run_main(run_scenarios, "--case", "prune-1", "--no-baseline", "--out", str(out))
        self.assertEqual(code, harness.EXIT_UNFINISHED)
        self.assertIn("eval failed: KeyError", output)
        self.assertTrue((out / "benchmark.json").exists())

    def test_scenario_preflight_checks_both_models(self):
        for mode, args in (("fail-all", []), ("fail-grader", ["--grader-model", "grader"])):
            with self.subTest(mode=mode):
                self.mode(mode)
                out = self.tmp / mode
                code, _ = self.run_main(run_scenarios, "--case", "prune-1", "--out", str(out), *args)
                self.assertEqual(code, harness.EXIT_UNFINISHED)
                self.assertFalse(out.exists(), "no case should run")

    def test_scenario_runner_rejects_unknown_selections(self):
        for args in (["--case", "prune-999"], ["--skill", "nope"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.run_main(run_scenarios, *args)

    def test_exports_write_per_skill_files(self):
        self.assertEqual(self.run_main(run_triggers, "--export", str(self.tmp / "triggers"))[0], 0)
        self.assertEqual(self.run_main(run_scenarios, "--export", str(self.tmp / "scenarios"))[0], 0)
        self.assertEqual(len(list((self.tmp / "triggers").glob("*.json"))), len(harness.SKILL_NAMES))
        prune = json.loads((self.tmp / "triggers" / "prune.json").read_text(encoding="utf-8"))
        self.assertEqual(prune, run_triggers.per_skill_sets(harness.load_triggers())["prune"])
        for name in harness.SKILL_NAMES:
            self.assertTrue((self.tmp / "scenarios" / name / "evals" / "evals.json").exists(), name)


if __name__ == "__main__":
    unittest.main()
