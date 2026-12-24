"""Check the comparison of no skills against the whole toolbox when nobody names a skill.

The runs use a fake client that prints what Claude Code documents. They show that the plan, the request, the
observation of skills and the report are right, and say nothing about what an agent would do.
"""

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import compare
import conditions
import harness
import providers
import run_tasks
import stand_in
import taskkit
import usage
import workflow_inputs
from test_tasks import call, needs_isolation

OUTBOX = taskkit.load_cases()["coverage-outbox"]
LONG = ("--case", "coverage-outbox", "--condition", "plain", "--condition", "worktree", "--invocation", "auto")
LONG = (*LONG, "--toolbox", "full", "--goal", "better", "--seed", "23", "--repeat", "2")
LISTED = [f"codepail:{name}" for name in harness.SKILL_NAMES]


def start(skills):
    return {**stand_in.CLAUDE_START, "skills": skills}


def observed(*events, listed=LISTED, finished=True, supplied=harness.SKILL_NAMES, skill="coverage"):
    """What the report would say about a run whose client printed these events."""
    printed = [start(listed), *events, *([stand_in.CLAUDE_END] if finished else [])]
    outcome = providers.Claude().parse(harness.Stream(printed, 0, 0, False, False, ""))
    gaps = () if finished else (providers.UNFINISHED,)
    outcome = outcome._replace(complete=finished, gaps=(*outcome.gaps, *gaps))
    supplied = list(supplied)
    run = {"skills": {**run_tasks.skill_use(OUTBOX, supplied, outcome), "observed": usage.observe(outcome)}}
    return usage.classify(skill, run)


class Observation(unittest.TestCase):
    def test_the_plugins_own_prefix_is_removed_and_no_other(self):
        names = {"ci": "ci", "codepail:ci": "ci", "other:ci": "other:ci", "a:codepail:ci": "a:codepail:ci"}
        for raw, name in names.items():
            with self.subTest(raw=raw):
                block = {"type": "tool_use", "name": "Skill", "input": {"skill": raw}}
                self.assertEqual(harness.skill_of_tool_use(block), name)
                self.assertEqual(harness.skill_source(block), ("call", raw), "the raw name is kept")

    def test_a_plugin_skill_counts_as_the_skill(self):
        found = observed(stand_in.claude_tool("Skill", skill="codepail:coverage"))
        self.assertEqual((found["available"], found["first"], found["loaded"]), ("yes", "relevant", "yes"))
        self.assertEqual(found["contaminated"], [])

    def test_another_plugins_skill_of_the_same_name_is_not_ours(self):
        found = observed(stand_in.claude_tool("Skill", skill="other:coverage"), listed=["other:coverage"])
        self.assertEqual((found["available"], found["first"], found["loaded"]), ("no", "foreign", "no"))

    def test_reading_the_skill_file_is_told_from_calling_it(self):
        path = "/home/x/.claude/skills/coverage/SKILL.md"
        outcome = providers.Claude().parse(
            harness.Stream(
                [start(LISTED), stand_in.claude_tool("Read", file_path=path), stand_in.CLAUDE_END],
                0,
                0,
                False,
                False,
                "",
            )
        )
        load = usage.observe(outcome._replace(complete=True))["loads"][0]
        self.assertEqual((load["skill"], load["via"], load["source"]), ("coverage", "read", path))

    def test_the_first_action_and_any_later_use_are_apart(self):
        look, load = stand_in.claude_tool("Bash", command="ls"), stand_in.claude_tool("Skill", skill="coverage")
        self.assertEqual(observed(look, load)["first"], "other-tool")
        self.assertEqual(observed(look, load)["loaded"], "yes")
        self.assertEqual(observed(look)["loaded"], "no")
        self.assertEqual(observed()["first"], "no-tool")

    def test_a_skill_that_failed_to_load_was_not_loaded(self):
        tried = stand_in.claude_tool("Skill", skill="coverage")
        found = observed(tried, stand_in.claude_result("tool-Skill", "Unknown skill", error=True))
        self.assertEqual((found["first"], found["loaded"]), ("relevant", "no"))

    def test_an_unfinished_run_knows_what_it_saw_and_nothing_else(self):
        found = observed(stand_in.claude_tool("Skill", skill="coverage"), finished=False)
        self.assertEqual((found["available"], found["first"], found["loaded"]), ("yes", "relevant", "yes"))
        found = observed(stand_in.claude_tool("Bash", command="ls"), finished=False)
        self.assertEqual((found["first"], found["loaded"]), ("other-tool", "unknown"), "it may have loaded one later")
        self.assertEqual(observed(finished=False)["first"], "unknown")
        nothing = usage.classify("coverage", {})
        self.assertEqual({nothing[name] for name in ("available", "first", "loaded")}, {"unknown"})

    def test_a_prerequisite_is_neither_the_skill_nor_a_stranger(self):
        found = observed(stand_in.claude_tool("Skill", skill="deliver"), skill="do-the-things")
        self.assertEqual(
            (found["first"], found["loaded"], found["prerequisite"], found["other"]),
            ("prerequisite", "no", "yes", "no"),
        )
        self.assertEqual(observed(stand_in.claude_tool("Skill", skill="retro"))["other"], "yes")

    def test_a_control_counts_any_codepail_skill_as_needless(self):
        self.assertEqual(observed(stand_in.claude_tool("Skill", skill="start-task"), skill=None)["loaded"], "yes")
        self.assertEqual(observed(stand_in.claude_tool("Edit", file_path="README.md"), skill=None)["loaded"], "no")

    def test_a_baseline_that_has_codepail_is_contaminated(self):
        self.assertEqual(observed(listed=["codepail:ci"], supplied=())["contaminated"], ["ci"])
        self.assertEqual(observed(listed=["other:ci", "init"], supplied=())["contaminated"], [])
        used = observed(stand_in.claude_tool("Skill", skill="codepail:retro"), listed=[], supplied=())
        self.assertEqual(used["contaminated"], ["retro"])

    def test_a_listed_skill_was_missed_only_if_the_whole_run_was_seen(self):
        look = stand_in.claude_tool("Bash", command="ls")
        self.assertEqual(observed(look)["missed"], "yes")
        self.assertEqual(observed(look, stand_in.claude_tool("Skill", skill="coverage"))["missed"], "no")
        self.assertEqual(observed(look, listed=[])["missed"], "no", "it was never offered")
        self.assertEqual(observed(look, finished=False)["missed"], "unknown", "it may have loaded it later")

    def test_the_first_action_is_unknown_when_an_earlier_one_may_be_unreadable(self):
        printed = [start(LISTED), stand_in.claude_tool("Skill", skill="coverage"), stand_in.CLAUDE_END]
        outcome = providers.Claude().parse(harness.Stream(printed, 0, 0, False, False, ""))
        seen = usage.observe(outcome._replace(complete=False, gaps=("1 unreadable lines",)))
        found = usage.classify("coverage", {"skills": {"observed": seen, "listed": LISTED}})
        self.assertEqual((found["first"], found["loaded"]), ("unknown", "yes"))


class Totals(unittest.TestCase):
    """The numbers of a report, from saved runs made up here."""

    def summary(self, *runs):
        """Of (case, repetition, request, skill loaded). A run with the request None left no result."""
        rows = []
        for case, number, request, skill in runs:
            score = None
            if request:
                loads = [{"skill": skill, "worked": True}] if skill else []
                first = {"kind": "skill" if skill else "none", "skill": skill}
                seen = {"complete": True, "first": first, "loads": loads}
                listed = {"observed": seen, "listed": LISTED, "supplied": harness.SKILL_NAMES}
                score = {"run": {"request": request, "skills": listed}}
            verdict = "pass" if score else "missing"
            rows.append(
                {"case": case, "condition": "worktree", "repetition": number, "verdict": verdict, "score": score}
            )
        cases = {"task": {"skill": "coverage"}, "other": {"skill": "coverage"}, "control": {"skill": None}}
        return usage.summarize({"cases": cases}, rows)

    def test_an_ordinary_request_is_never_counted_as_a_task(self):
        side = self.summary(("task", 1, "a", "coverage"), ("control", 1, "b", "retro"), ("control", 2, "b", None))
        side = side["conditions"]["worktree"]
        self.assertEqual((side["tasks"], side["controls"], side["runs"]), (1, 2, 3))
        self.assertEqual(side["loaded"], {"yes": 1})
        self.assertEqual(side["outcomes"], {"yes": {"pass": 1}})
        self.assertEqual(side["needless"], {"yes": 1, "no": 1})

    def test_requests_are_the_same_only_when_every_run_of_a_case_shows_it(self):
        for text, runs in (
            ("yes", (("task", 1, "a", None), ("task", 2, "a", None), ("other", 1, "b", None))),
            ("no", (("task", 1, "a", None), ("task", 2, "changed", None), ("other", 1, "b", None))),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.summary(*runs)["same_request"], text)
        # Results saved before requests were recorded don't say what was asked.
        run = {"case": "task", "condition": "worktree", "repetition": 1, "verdict": "pass"}
        run["score"] = {"run": {"skills": {"listed": []}}}
        found = usage.summarize({"cases": {"task": {"skill": "coverage"}}}, [run])
        self.assertEqual(found["same_request"], "unknown")

    def test_the_cost_of_a_pass_includes_failures_and_is_never_guessed(self):
        for text, passes, total, known in (
            ("$1.50", 2, 3.0, 4),
            ("unknown", 2, 3.0, 3),
            ("no full pass", 0, 3.0, 4),
        ):
            with self.subTest(text=text):
                side = {"passes": passes, "usd": {"total": total, "known": known, "of": 4}}
                self.assertEqual(compare.per_pass(side), text)


class Preset(unittest.TestCase):
    def plan(self, *options):
        """The plan these options make, without starting anything."""
        made = []
        with patch.object(run_tasks, "print_plan", lambda plan, *rest: made.append(plan)):
            status, text = call("run", *options)
        self.assertEqual(status, 0, text)
        self.assertIn("Nothing was started", text)
        return made[0]

    def test_it_is_the_long_command(self):
        self.assertEqual(self.plan("--preset", "automatic", "--max-usd", 16), self.plan(*LONG, "--max-usd", 16))

    def test_it_makes_exactly_one_attempt_of_each_kind_per_repetition(self):
        plan = self.plan("--preset", "automatic")
        wanted = [["coverage-outbox", name, number] for name in ("plain", "worktree") for number in (1, 2)]
        self.assertEqual(sorted(plan["schedule"]), wanted)
        self.assertEqual(plan["limits"]["runs"], 4)
        self.assertEqual((plan["baseline"], plan["candidate"]), ("plain", "worktree"))
        self.assertEqual(plan["conditions"]["plain"]["skills"], {})
        self.assertEqual(sorted(plan["conditions"]["worktree"]["skills"]), harness.SKILL_NAMES)
        self.assertEqual(len(OUTBOX.faults), 16)
        self.assertEqual(plan["cases"]["coverage-outbox"]["known"], ["acknowledged during the write, undone on error"])

    def test_what_makes_it_the_comparison_cannot_be_changed(self):
        for option in (("--invocation", "direct"), ("--toolbox", "required"), ("--condition", "current")):
            with self.subTest(option=option):
                status, text = call("run", "--preset", "automatic", *option)
                self.assertEqual(status, 2)
                self.assertIn("sets --", text)
        self.assertEqual(self.plan("--preset", "automatic", "--repeat", 3, "--seed", 5)["seed"], 5)

    def test_the_plan_says_how_skills_are_offered(self):
        text = call("run", "--preset", "automatic")[1]
        self.assertIn("names no skill", text)
        self.assertIn("every skill of a condition", text)

    def test_the_commands_in_the_guide_parse_and_only_plan(self):
        guide = (ROOT / "evals/automatic.md").read_text(encoding="utf-8").replace("\\\n", " ")
        guide = guide.replace("$MODEL", "claude-opus-5-6").replace("$EFFORT", "high").replace('"', "")
        lines = [line for line in guide.splitlines() if line.startswith("python3 evals/run_tasks.py")]
        plans = [line.split()[2:] for line in lines if line.split()[2] in ("run", "smoke")]
        self.assertEqual(sum("--live" in words for words in plans), 2)
        for words in plans:
            with self.subTest(command=words):
                status, text = call(*(word for word in words if word != "--live"))
                self.assertEqual(status, 0, text)
                self.assertIn("Nothing was started", text)
        given = next(line for line in guide.splitlines() if line.startswith("gh workflow run")).split("-f ")[1:]
        env = {name.strip().upper(): value.strip() for name, value in (part.split("=") for part in given)}
        commands = workflow_inputs.commands(workflow_inputs.read(env))
        self.assertEqual(commands["task"][commands["task"].index("--max-usd") + 1], "16")

    def test_an_ordinary_request_can_be_the_control(self):
        plan = self.plan("--preset", "automatic", "--case", "ordinary-heading")
        self.assertIsNone(plan["cases"]["ordinary-heading"]["skill"])
        self.assertEqual(plan["limits"]["runs"], 4)

    def test_plain_runs_keep_their_defaults(self):
        # The default baseline is an older commit, which a shallow clone doesn't have.
        with patch.object(conditions, "PINNED", "HEAD"):
            plan = self.plan("--case", "coverage-outbox")
        kept = [plan[name] for name in ("order", "invocation", "toolbox", "repeat", "seed")]
        self.assertEqual(kept, [["current", "worktree"], "direct", "required", 1, 1])


@needs_isolation
class Comparison(unittest.TestCase):
    """Whole experiments with a fake client, from the preset to the report."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.out = self.tmp / "out"
        examples = taskkit.TASKS / "coverage-outbox" / "examples"
        self.strong = (examples / "watches_the_write.py").read_text(encoding="utf-8")
        self.weak = (examples / "final_state_only.py").read_text(encoding="utf-8")

    def run_with(self, events, *options, full=None, plain=None, listed=("coverage",), **config):
        printed = [start(list(listed)), *events, stand_in.CLAUDE_END]
        files = {"files": {"test_added.py": full or self.strong}, "plain": plain or self.weak}
        client = stand_in.write(self.tmp, "claude", printed, **files, **config)
        given = ("--stand-in", client, "--out", self.out, "--repeat", 1, *options)
        status, text = call("run", "--preset", "automatic", *given)
        return status, text, json.loads((self.out / "report.json").read_text())

    def test_a_pass_without_any_skill_still_counts(self):
        _, text, report = self.run_with([], listed=[])
        self.assertEqual((report["counts"]["win"], report["conditions"]["worktree"]["passes"]), (1, 1))
        side = report["skills"]["conditions"]["worktree"]
        self.assertEqual((side["loaded"], side["first"]), ({"no": 1}, {"no-tool": 1}))
        self.assertIn("worktree, runs that didn't load it: 1 pass", text)

    def test_the_right_skill_with_a_poor_result_is_a_failure(self):
        _, text, report = self.run_with([stand_in.claude_tool("Skill", skill="codepail:coverage")], full=self.weak)
        self.assertEqual(report["conditions"]["worktree"]["passes"], 0)
        self.assertEqual(report["skills"]["conditions"]["worktree"]["first"], {"relevant": 1})
        self.assertIn("worktree, runs that loaded the relevant skill: 1 fail", text)
        self.assertIn("known regression missed: acknowledged during the write, undone on error", text)

    def test_a_contaminated_baseline_is_in_plain_sight(self):
        _, text, report = self.run_with([])
        self.assertEqual(report["skills"]["conditions"]["plain"]["clean"], {"no": 1})
        self.assertIn("**Contaminated:** coverage-outbox, plain, run 1 had coverage", text)

    def test_unfinished_runs_stay_in_the_count_as_unknown(self):
        _, text, report = self.run_with([], exit=1, listed=[])
        self.assertEqual(report["counts"]["incomplete"], 1)
        self.assertEqual(report["skills"]["conditions"]["worktree"]["loaded"], {"unknown": 1})
        self.assertIn("0/1 (1 unknown)", text)

    def test_a_client_that_cannot_show_skills_leaves_them_unknown(self):
        printed = [*stand_in.CODEX_START, stand_in.CODEX_COMMAND, stand_in.CODEX_TEXT, stand_in.CODEX_END]
        client = stand_in.write(self.tmp, "codex", printed, files={"test_added.py": self.strong}, plain=self.weak)
        given = ("--provider", "codex", "--stand-in", client, "--out", self.out, "--repeat", 1)
        self.assertEqual(call("run", "--preset", "automatic", *given)[0], 0)
        side = json.loads((self.out / "report.json").read_text())["skills"]["conditions"]["worktree"]
        self.assertEqual(
            {name: side[name] for name in ("available", "first", "loaded", "clean")},
            {name: {"unknown": 1} for name in ("available", "first", "loaded", "clean")},
        )

    def test_both_sides_get_the_same_request_and_nothing_names_a_skill(self):
        with patch.object(run_tasks.providers.Provider, "act", autospec=True) as act:
            homes = []

            def look(provider, request, workspace, home, **options):
                skills = sorted(path.name for path in (Path(home) / ".claude/skills").iterdir())
                homes.append((request.encode(), skills, str(workspace), str(home)))
                return providers.failure("cancelled", "not needed")

            act.side_effect = look
            self.run_with([])
        self.assertEqual({request for request, *_ in homes}, {OUTBOX.prompt().encode()})
        self.assertEqual(sorted(skills for _, skills, *_ in homes), [[], harness.SKILL_NAMES])
        for request, _, *folders in homes:
            for text in (request.decode(), *folders):
                self.assertNotRegex(text.lower(), "codepail|coverage|skill")

    def test_the_settings_and_options_do_not_name_a_skill(self):
        client = providers.Claude()
        settings = json.dumps(client.settings(Path("/home/x"), Path("/work")))
        settings += json.dumps(client.act_arguments("the request", "a-model", "high", 4))
        for name in harness.SKILL_NAMES:
            self.assertNotIn(f'"{name}', settings)
        self.assertNotIn("codepail", settings.lower())

    def test_the_request_is_recorded(self):
        _, text, report = self.run_with([], listed=[])
        self.assertEqual(report["skills"]["same_request"], "yes")
        self.assertIn("byte for byte: yes", text)
        scores = [json.loads(path.read_text()) for path in self.out.rglob("score.json")]
        self.assertEqual({s["run"]["request"] for s in scores}, {hashlib.sha256(OUTBOX.prompt().encode()).hexdigest()})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_tasks.main(["replay", str(self.out)]), 0)


if __name__ == "__main__":
    unittest.main()
