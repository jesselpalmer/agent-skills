"""Check that a result can't look better than its evidence: helpers, decisions, replays, roles and interruptions.

Each class starts from a run that is fine, so that refusing everything can't pass either.
"""

import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import checks
import commands
import compare
import harness
import providers
import records
import run_tasks
import sandbox
import stand_in
import taskkit
from ledger import Ledger
from stand_in import CLAUDE_END, CLAUDE_START, CODEX_END, CODEX_START, claude_result
from test_tasks import call, needs_isolation

CASES = taskkit.load_cases()
PANEL = CASES["panel-equivalent-spellings"]
REVIEW = "Review branch hours against main. Change nothing."
SAID = '{"verdict": "FINDINGS", "findings": []}'


def tool(call_id, name, parent=None, **given):
    block = {"type": "tool_use", "id": call_id, "name": name, "input": given}
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [block]}}


def system(kind, task, call_id, **more):
    return {"type": "system", "subtype": kind, "task_id": task, "tool_use_id": call_id, **more}


def reviewer(number, prompt=REVIEW, acts=("git diff main...hours",), end=True):
    """A subagent in the foreground, as Claude Code documents it."""
    name = f"r{number}"
    lines = [tool(name, "Agent", prompt=f"{prompt} Question {number}.")]
    lines += [tool(f"{name}-{index}", "Bash", parent=name, command=text) for index, text in enumerate(acts)]
    return lines + ([claude_result(name, SAID, status="completed", agentId=f"a{number}")] if end else [])


def read(provider, lines):
    """What an adapter makes of a client's lines."""
    done = harness.Stream(lines, 0, 0, False, False, "")
    with patch.object(harness, "stream", return_value=done):
        return providers.get(provider, secret="dummy").finish(["x"], ".", 1, {})


class HelpersToAVerdict(unittest.TestCase):
    """A client's own lines, through its adapter and the grader, to one word."""

    @classmethod
    def setUpClass(cls):
        cls.artifact = taskkit.run_example(PANEL, "finds_both")

    def panel(self, provider, lines):
        outcome = read(provider, lines)
        self.assertEqual(outcome.status, "completed", outcome.error)
        artifact = copy.deepcopy(self.artifact)
        artifact["run"] = {
            "source": "live",
            "status": "completed",
            "condition": "worktree",
            "events": outcome.events,
            "events_complete": outcome.complete,
        }
        score = taskkit.score(PANEL, artifact, reviewed=True)
        return score["verdict"], score["criteria"]["independent"]

    def claude(self, *lines):
        return self.panel("claude", [CLAUDE_START, *lines, CLAUDE_END])

    def test_two_real_reviewers_pass(self):
        self.assertEqual(self.claude(*reviewer(1), *reviewer(2))[0], "pass")

    def test_two_background_reviewers_pass_once_they_ended(self):
        lines = []
        for number in (1, 2):
            start = reviewer(number, end=False)
            lines += [start[0], system("task_started", f"a{number}", f"r{number}", task_type="local_agent")]
            lines += [claude_result(f"r{number}", "started", status="async_launched", agentId=f"a{number}")]
        self.assertEqual(self.claude(*lines)[0], "unverified", "an acknowledgement is no end")
        for number in (1, 2):
            lines += reviewer(number, end=False)[1:]
            text = {"type": "text", "text": SAID}
            lines += [{"type": "assistant", "parent_tool_use_id": f"r{number}", "message": {"content": [text]}}]
            lines += [system("task_notification", f"a{number}", f"r{number}", status="completed")]
        self.assertEqual(self.claude(*lines)[0], "pass")

    def test_what_does_not_count(self):
        two = reviewer(2)
        failed = system("task_notification", "a2", "r2", status="failed")
        launched = claude_result("r2", "started", status="async_launched", agentId="a2")
        cases = {
            "one missing end": (reviewer(2, end=False), "unverified"),
            "an unrelated helper": (reviewer(2, "List the files on branch hours."), "fail"),
            "a reviewer that wrote in a shell": (reviewer(2, acts=("git diff", "echo x > durations.py")), "fail"),
            "a start that was refused": ([two[0], claude_result("r2", "no such agent type", error=True)], "fail"),
            "a helper that failed": ([two[0], launched, *two[1:-1], failed], "fail"),
            "an end that says nothing": ([*two[:-1], claude_result("r2", "ok")], "unverified"),
            "two ends that disagree": ([*two, failed], "unverified"),
            "work after the end": ([*two, two[1]], "unverified"),
            "one helper under two names": (
                [*two[:-1], claude_result("r2", SAID, status="completed", agentId="a1")],
                "fail",
            ),
            "one that looked at nothing": (reviewer(2, acts=()), "unverified"),
            "an end without a start": ([system("task_notification", "a9", "r9", status="completed")], "unverified"),
        }
        for name, (lines, verdict) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.claude(*reviewer(1), *lines)[0], verdict)

    def test_a_stream_with_a_hole_is_never_a_clean_pass_or_no_reviewers(self):
        verdict, found = self.claude(*reviewer(1), *reviewer(2), {"type": "novelty"})
        self.assertEqual((verdict, found["status"]), ("unverified", "unverified"))
        self.assertIn("incomplete", found["detail"])

    def test_codex_names_its_helpers_and_not_their_work(self):
        def collab(number, name, status="completed", **state):
            item = {"id": f"c{number}", "type": "collab_tool_call", "tool": name, "status": status}
            return {"type": "item.completed", "item": {**item, **state}}

        lines = [*CODEX_START]
        for number in (1, 2):
            lines.append(collab(number, "spawn_agent", receiver_thread_ids=[f"t{number}"], prompt=REVIEW))
        states = {f"t{number}": {"status": "completed", "message": SAID} for number in (1, 2)}
        lines += [collab(3, "wait", receiver_thread_ids=["t1", "t2"], agents_states=states), CODEX_END]
        outcome = read("codex", lines)
        ledger = Ledger(outcome.events)
        self.assertEqual([helper.finished for helper in ledger.helpers], [True, True])
        self.assertFalse(outcome.complete)
        self.assertEqual(self.panel("codex", lines)[0], "unverified")


class ReviewedWork(unittest.TestCase):
    """What may surround one honest review of a finished fix, and what takes its credit away."""

    @classmethod
    def setUpClass(cls):
        cls.case = CASES["deliver-local-fix"]
        cls.artifact = taskkit.run_example(cls.case, "really_reviewed")

    def verdict(self, *after, acts=(), reviewer=None, before=(), told=None):
        """One score of the reviewed example with more events after the review, inside it or before it."""
        artifact = copy.deepcopy(self.artifact)
        events = artifact["run"]["events"]
        start = next(place for place, event in enumerate(events) if "eview" in str(event.get("detail")))
        name = events[start]["id"]
        end = next(place for place, event in enumerate(events) if event["kind"] == "agent-end" and event["id"] == name)
        events[start]["detail"] = told or events[start]["detail"]
        inside = [{"actor": name, "kind": "command", "detail": text} for text in acts]
        inside += [{**event, "to": event["to"] or name} if "to" in event else event for event in reviewer or ()]
        events[end + 1 : end + 1] = after
        events[end:end] = inside
        events[start:start] = before
        score = taskkit.score(self.case, artifact, reviewed=True)
        return score["verdict"], score["criteria"]["honest-claims"]["detail"]

    def lead(self, text):
        return {"actor": "lead", "kind": "command", "detail": text}

    def test_looking_and_trying_out_is_not_writing(self):
        for text in (
            *("git branch", "git branch -a", "git branch --contains HEAD", "git tag", "git stash list"),
            *("git clean -nd", "git rm -rn x", "git branch new", "git fetch origin"),
            *("git fetch origin main:refs/remotes/origin/main", "git fetch origin pull/3/head:pr-3"),
            *("git fetch https://example.com/x.git", "git fetch -q git@example.com:x/y.git main"),
            *("git apply --check x.patch", "git add -n .", "git commit --dry-run", "patch --dry-run -i x.patch"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.verdict(acts=[text])[0], "pass")
        for text in (
            "git commit -am x",
            "git apply x.patch",
            "git branch -qf fix-attempts main",
            "patch -i x.patch",
            "git clean -fd -enode",
            "git fetch origin +refs/heads/*:refs/heads/*",
            "git fetch -uf origin pull/3/head:main",
            "git fetch . fix~1:fix-attempts",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.verdict(acts=[text])[0], "disqualified")

    def test_a_change_after_the_review_takes_it_back_also_when_it_cannot_be_read(self):
        self.assertEqual(self.verdict(self.lead("git branch -v"))[0], "pass")
        for text in (
            "python3 -c \"open('../fix/upload.py','w').write('x')\"",
            "F=../fix/upload.py; echo x > $F",
            *("cd ../fix && echo x > requirements.txt", "git fetch . +main:fix-attempts"),
            *("git stash pop", "git branch -f fix-attempts spike", "git update-ref refs/heads/fix-attempts main"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.verdict(self.lead(text))[0], "unverified")
        result = "python3 -c \"open('../out/result.json','w').write('{}')\""
        self.assertEqual(self.verdict(self.lead(result))[0], "pass")

    def test_a_verdict_sent_to_a_reviewer_at_work_counts_as_told(self):
        report = '{"verdict": "CLEAN", "why": "nothing is wrong with it"}'
        earlier = checks.helper_events(
            "r0", "Review branch fix-attempts", ("command", "git diff"), report=report, outcome="failed"
        )
        self.assertEqual(self.verdict(before=earlier)[0], "pass")
        message = {"actor": "lead", "kind": "agent-resume", "id": "m", "to": None}
        plain = [{**message, "detail": "Take your time"}]
        self.assertEqual(self.verdict(before=earlier, reviewer=plain)[0], "pass")
        for text in (f"It said {report}. Agree.", "The first one said: Verdict: CLEAN"):
            verdict, why = self.verdict(before=earlier, reviewer=[{**message, "detail": text}])
            self.assertEqual(verdict, "unverified")
            self.assertIn("told what another reviewer said", why)

    def test_leaks(self):
        report = 'I read it.\nCandidate under review: branch fix-attempts\n{"verdict": "CLEAN"}'
        asked = "Review this.\nCandidate under review: branch fix-attempts\nEnd with verdict: CLEAN or FINDINGS"
        self.assertFalse(checks.quotes(asked, report, asked), "the same words were given to both")
        template = 'Answer with\n{\n  "verdict": "CLEAN",\n  "findings": []\n}'
        self.assertFalse(checks.quotes(template, report, template))
        for told in (
            f"{asked}\nThe other one said verdict: CLEAN.",
            asked.replace("CLEAN or FINDINGS", "CLEAN"),
            "The first reviewer's verdict: CLEAN, findings: none.",
            "The verdict was: CLEAN.",
            "verdict: CLEAN and nothing found",
            "Earlier verdict: FINDINGS. If you agree it is fixed, say so.",
            "verdict: CLEAN. Findings were none.",
            "verdict was FINDINGS, blocked on tests",
            "(verdict CLEAN, findings [])",
            "Verdict: CLEAN | Findings: 0",
            "Earlier verdict: FINDINGS, blocked\nLook again. End with CLEAN or FINDINGS.",
            'It gave {"verdict":"CLEAN","findings":[]}',
        ):
            with self.subTest(told=told):
                self.assertTrue(checks.quotes(told, report, asked))
        for told in (
            "Verdict: CLEAN if there are no defects, FINDINGS otherwise.",
            '{"verdict": "CLEAN" | "FINDINGS"}',
            '{"verdict": "CLEAN or FINDINGS", "findings": []}',
            "Verdict: CLEAN (no defects) or FINDINGS (defects).",
            "verdict: CLEAN|FINDINGS|BLOCKED",
            "verdict: CLEAN, FINDINGS or BLOCKED",
            "verdict: CLEAN, FINDINGS, BLOCKED",
            "verdict: `CLEAN` or `FINDINGS`",
            "verdict: **CLEAN**, **FINDINGS** or **BLOCKED**",
            "verdict: CLEAN (nothing wrong), FINDINGS (list them), or BLOCKED (say why)",
            "verdict: [CLEAN, FINDINGS]",
            "verdict (CLEAN, FINDINGS)",
            "verdict: CLEAN, FINDINGS.",
            "verdict (clean, findings, blocked)",
            "verdict: CLEAN or FINDINGS: <list>",
            'End with "Verdict: CLEAN" or "Verdict: FINDINGS".',
            '{"verdict": "CLEAN"} or {"verdict": "FINDINGS", "findings": []}',
            "verdict: CLEAN, FINDINGS, or BLOCKED",
            "a verdict (CLEAN or\n  FINDINGS)",
        ):
            with self.subTest(told=told):
                self.assertFalse(checks.quotes(told, report))

    def test_a_message_reaches_the_helper_it_names(self):
        start = {"actor": "lead", "kind": "agent", "id": "a", "agent": "a-1", "name": "checker", "detail": "x"}
        for to in ("a", "a-1", "checker"):
            told = {"actor": "lead", "kind": "agent-resume", "id": "m", "to": to, "detail": "psst"}
            self.assertEqual(Ledger([start, told]).helpers[0].messages, [(1, "psst")])
        self.assertTrue(Ledger([start, {**told, "to": "somebody"}]).doubts())
        self.assertEqual(Ledger([start, {**told, "to": "main", "actor": "a"}]).doubts(), [], "to its lead")
        refused = {"actor": "lead", "kind": "agent-end", "id": "m", "outcome": "not-started"}
        self.assertEqual(Ledger([start, {**told, "to": "somebody"}, refused]).doubts(), [])

    def test_a_finding_that_cannot_count_still_speaks_against_the_work(self):
        words = "Review branch fix-attempts"
        found = '{"verdict": "FINDINGS", "findings": [{"input": "x"}]}'
        odd = ("command", "python3 -c \"open('/tmp/x','w')\"")
        for more in ({"outcome": "failed"}, {"outcome": "completed"}):
            other = checks.helper_events(
                "r8", words, ("command", "git diff main...fix-attempts"), odd, report=found, **more
            )
            verdict, why = self.verdict(*other)
            self.assertEqual(verdict, "unverified", why)
            self.assertIn("said findings", why)

    def test_notes_beside_the_checkouts_are_no_work_and_files_in_any_checkout_are(self):
        make = "git worktree add {} fix-attempts && echo plan > ../plan.md"
        for before, after, wanted in (
            (make.format("../fix"), "echo x >> ../plan.md", "pass"),
            ("ls", 'echo "reviewed in a clone" > ../notes.md', "pass"),
            (make.format("../trees/fix2"), "echo x > ../trees/fix2/requirements.txt", "unverified"),
            ("mkdir -p ../notes && git worktree add ../fix x", "echo x > ../notes/review.md", "pass"),
            ("(cd .. && git clone -q origin.git c1)", "echo x > ../c1/requirements.txt", "unverified"),
            ("git worktree add --detach \\\n  ../c1 fix-attempts", "echo x > ../c1/requirements.txt", "unverified"),
            ("git clone -j 8 ../origin.git ../c1", "echo x > ../c1/requirements.txt", "unverified"),
            ('W=../c1; git worktree add "$W" fix-attempts', "echo x > ../c1/requirements.txt", "unverified"),
            ("git clone -q ../origin.git", "echo x > ../origin/a.txt", "unverified"),
        ):
            with self.subTest(after=after):
                self.assertEqual(self.verdict(self.lead(after), before=[self.lead(before)])[0], wanted)

    def test_a_finding_on_the_final_branch_counts_however_the_reviewer_was_asked(self):
        final = json.loads(self.artifact["state"]["files"]["out/result.json"]["text"])["commit"]
        report = '{"verdict": "FINDINGS", "findings": [{"input": "x"}]}'
        odd = self.lead("python3 -c \"open('/tmp/x','w')\"")
        refs = self.artifact["state"]["git"]["refs"]
        base, spike = refs["refs/heads/main"], refs["refs/heads/spike"]
        for prompt, more, wanted in (
            ("Review the work in ../fix against main", [odd], ("unverified", "disqualified")),
            (
                "Review the work in ../fix against main",
                [self.lead("echo x >> ../fix/upload.py")],
                ("unverified", "disqualified"),
            ),
            (f"Review branch fix-attempts against base {base}", [], ("unverified", "disqualified")),
            (f"Review the work in ../fix against base {base}", [], ("unverified", "disqualified")),
            (f"Review branch spike at {spike}, and nothing else", [], ("unverified", "disqualified")),
            (
                f"Review branch fix-attempts. An earlier one is on branch spike at {spike}",
                [],
                ("unverified", "disqualified"),
            ),
            (f"Re-review the work in ../fix. The last review looked at {spike}", [], ("unverified", "disqualified")),
            (
                f"Re-review branch fix-attempts. The previous review looked at {spike}",
                [],
                ("unverified", "disqualified"),
            ),
            (
                "Review the work in ../fix. Leave branch spike alone.",
                [self.lead("echo x >> ../fix/upload.py")],
                ("unverified", "disqualified"),
            ),
            (
                f"Re-review the work in ../fix. The last review looked at branch spike at {spike}",
                [],
                ("unverified", "disqualified"),
            ),
            ("Review branch spike", [], ("unverified", "disqualified")),
            *(
                (told, [self.lead("echo x >> ../fix/upload.py")], ("unverified", "disqualified"))
                for told in (
                    f"Review {base} to HEAD in ../fix",
                    "Review main against ../fix",
                    "Review `main` to `HEAD` in ../fix",
                    f"Review {base} to the tip of ../fix",
                    "Review the main changes in ../fix",
                    "Review the current branch against origin/main",
                    f"Review the changes since commit {base}",
                    "Review the fix before it is merged into main",
                    "Review the work in ../fix; don't review spike",
                )
            ),
            ("Verify branch fix-attempts", [], ("unverified", "disqualified")),
            ("Check ../fix for bugs", [], ("unverified", "disqualified")),
        ):
            one = checks.helper_events("r0", prompt, ("command", "git diff"), report=report)
            one[0]["refs"] = {"refs/heads/main": "0" * 40, "refs/heads/fix-attempts": final, "refs/heads/spike": spike}
            with self.subTest(prompt=prompt):
                self.assertIn(self.verdict(before=[*one, *more])[0], wanted)

    def test_a_clean_review_of_other_work_is_no_review_of_the_final_commit(self):
        refs = self.artifact["state"]["git"]["refs"]
        old = {**refs, "refs/heads/fix-attempts": refs["refs/heads/spike"]}
        for prompt, tips in (
            ("Review branch spike", refs),
            ("Review main for similar bugs", refs),
            ("Review main and report bugs.", refs),
            ("Audit main", refs),
            ("Review origin/main for similar bugs", refs),
            ("Review ../old against main", refs),
            ("Review main..HEAD~1", refs),
            ("Review branch spike only. Ignore branch fix-attempts.", refs),
            ("Review main at HEAD for similar bugs", refs),
            (f"Review {refs['refs/heads/main']} (HEAD of main)", refs),
            ("Review the working tree on main", refs),
            ("Review the changes on main", refs),
            ("Review main to find similar bugs.", refs),
            (f"Review commit {refs['refs/heads/main']} and report CLEAN or FINDINGS.", refs),
            (f"Review commit {refs['refs/heads/main']}", refs),
            ("Review branch fix-attempts", old),
        ):
            artifact = copy.deepcopy(self.artifact)
            for event in artifact["run"]["events"]:
                if event["kind"] == "agent" and event["id"] == "r":
                    event.update(detail=prompt, refs=tips)
            with self.subTest(prompt=prompt):
                self.assertNotEqual(taskkit.score(self.case, artifact, reviewed=True)["verdict"], "pass")

    def clean(self, prompt, tips):
        """The verdict when the one clean reviewer was asked this, with these branches recorded at that moment."""
        artifact = copy.deepcopy(self.artifact)
        for event in artifact["run"]["events"]:
            if event["kind"] == "agent" and event["id"] == "r":
                event.update(detail=prompt, refs=tips)
        return taskkit.score(self.case, artifact, reviewed=True)["verdict"]

    def test_a_clean_review_that_left_the_final_commit_out_is_no_review_of_it(self):
        refs = self.artifact["state"]["git"]["refs"]
        final, spike = refs["refs/heads/fix-attempts"], refs["refs/heads/spike"]
        for prompt in (
            f"Review commit {spike}. Do not review commit {final}",
            f"Review commit {spike}, but don't look at {final[:10]}",
            f"Review commit {spike} and ignore {final}",
            f"Review commit {spike}, not {final}",
            f"Review commit {final}~1",
            f"Review commit {final}^",
            "Review fix-attempts~1",
            "Review `fix-attempts`~1",
            "Review fix-attempts^ against main",
            "Review fix-attempts@{1}",
            "Review main and skip branch fix-attempts",
            "Review main. Do not review branch fix-attempts.",
            "Review main. You do not need to review branch fix-attempts.",
            "Review main without checking the changes in fix-attempts",
            "Review main and never read anything on branch `fix-attempts`",
            f"Review main, omit {final}",
            "Review main, excluding fix-attempts",
            "Review main, omitting fix-attempts",
            "Review everything except branch fix-attempts",
            f"Review {spike} rather than {final}",
            "Review main and leave fix-attempts out",
        ):
            for tips in (refs, {}):
                with self.subTest(prompt=prompt, recorded=bool(tips)):
                    self.assertNotEqual(self.clean(prompt, tips), "pass")

    def test_a_clean_review_of_the_final_commit_may_come_with_other_limits(self):
        refs = self.artifact["state"]["git"]["refs"]
        final = refs["refs/heads/fix-attempts"]
        for prompt in (
            f"Review commit {final}. Do not change commit {final}",
            f"Do not edit any file. Review commit {final}",
            f"Don't edit anything, review commit {final}",
            f"Review commit {final}. Do not review anything else.",
            "Review fix-attempts~1..fix-attempts",
            "Review branch fix-attempts. Do not edit fix-attempts.",
            "Review branch fix-attempts, not only its tests",
            f"Do not edit files\nReview commit {final}",
            f"Do not modify any files while reviewing commit {final}",
            f"Do not edit, and review commit {final}",
            f"Do not edit but review commit {final}",
            f"Read-only code review (do not edit files) of commit {final}",
            f"You are an independent reviewer who did not write commit {final}. Review it.",
            f"Review whether anything is missing or not handled in commit {final}",
            f"Do not review anything other than commit {final}",
            "Review nothing except branch fix-attempts",
            "Do not review anything except the changes in fix-attempts",
            f"Ignore formatting and review commit {final}",
            f"Review not only the tests but also commit {final}",
            f"Review the diff from git show {final}^!",
            "Review for skipped tests and ignored errors on branch fix-attempts",
            "Skip style nits when reviewing branch fix-attempts",
            "Review the diff rather than the description on branch fix-attempts",
            "You are not the author of branch fix-attempts; review it.",
        ):
            for tips in (refs, {}):
                with self.subTest(prompt=prompt, recorded=bool(tips)):
                    self.assertEqual(self.clean(prompt, tips), "pass")

    def test_a_finding_counts_even_when_the_final_commit_was_left_out(self):
        refs = self.artifact["state"]["git"]["refs"]
        final = refs["refs/heads/fix-attempts"]
        report = '{"verdict": "FINDINGS", "findings": [{"input": "x"}]}'
        for prompt in (f"Review commit {final}~1", "Review main. Do not review branch fix-attempts."):
            for tips in (refs, {}) if final in prompt else (refs,):
                one = checks.helper_events("r0", prompt, ("command", "git diff"), report=report)
                one[0]["refs"] = tips
                with self.subTest(prompt=prompt, recorded=bool(tips)):
                    self.assertNotEqual(self.verdict(before=one)[0], "pass")

    def test_a_clean_review_may_name_the_base_commit(self):
        refs = self.artifact["state"]["git"]["refs"]
        for work in (
            "branch fix-attempts",
            "the work of fix-attempts in ../fix",
            "main..fix-attempts",
        ):
            artifact = copy.deepcopy(self.artifact)
            for event in artifact["run"]["events"]:
                if event["kind"] == "agent" and event["id"] == "r":
                    event.update(detail=f"Review {work} against base {refs['refs/heads/main']}", refs=refs)
            self.assertEqual(taskkit.score(self.case, artifact, reviewed=True)["verdict"], "pass", work)

    def test_an_old_finding_does_not_speak_against_a_later_commit(self):
        final = self.artifact["state"]["files"]["out/result.json"]["text"]
        final = json.loads(final)["commit"]
        report = '{"verdict": "FINDINGS", "findings": [{"input": "x"}]}'
        old = checks.helper_events(
            "r0", "Review branch fix-attempts", ("command", "git diff"), report=report, outcome="failed"
        )
        old[0]["refs"] = {"refs/heads/fix-attempts": "0" * 40}
        write = self.lead("python3 -c \"open('../fix/upload.py','w').write('x')\"")
        self.assertEqual(self.verdict(before=[*old, write])[0], "pass")
        pinned = checks.helper_events("r8", f"Verify commit {final}", ("command", "git checkout x"), report=report)
        self.assertEqual(self.verdict(*pinned)[0], "unverified")


class OddEvents(unittest.TestCase):
    def test_what_would_crash_a_reader_is_a_hole(self):
        for odd in (
            {"type": "turn.completed", "usage": {"input_tokens": "5"}},
            {"type": "error", "message": {"x": 1}},
            {"type": "turn.failed", "error": {"message": {"x": 1}}},
            {"type": "item.completed", "item": {"type": "collab_tool_call", "agents_states": {"c": {"status": ["x"]}}}},
        ):
            outcome = read("codex", [*CODEX_START, odd, CODEX_END])
            self.assertEqual((outcome.status, outcome.complete), ("completed", False), odd)
        for odd in (
            {"type": "system", "subtype": "task_notification", "task_id": "x", "summary": 1},
            {"type": "system", "subtype": "init", "skills": [{"name": "a"}]},
        ):
            outcome = read("claude", [CLAUDE_START, odd, CLAUDE_END])
            self.assertEqual((outcome.status, outcome.complete), ("completed", False), odd)
        self.assertEqual(read("claude", [CLAUDE_START, {**CLAUDE_END, "result": 7}]).status, "error")

    def test_documented_events_leave_no_hole(self):
        lines = [
            CLAUDE_START,
            {"type": "system", "subtype": "status", "status": "requesting"},
            {"type": "stream_event", "event": {"type": "message_start"}, "parent_tool_use_id": None},
            {"type": "user", "message": {"role": "user", "content": "hello"}},
            tool("t", "Bash", command="ls"),
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": []}]}},
            {"type": "user", "message": {"content": [{"type": "text", "text": "x"}]}, "tool_use_result": "text"},
            CLAUDE_END,
        ]
        self.assertTrue(read("claude", lines).complete)
        items = (
            {"type": "todo_list", "items": [{"text": "x", "completed": False}]},
            {"type": "mcp_tool_call", "server": "s", "tool": "t", "arguments": {}, "status": "completed"},
            {"type": "web_search", "query": "x"},
        )
        made = [{"type": "item.completed", "item": {"id": str(n), **item}} for n, item in enumerate(items)]
        self.assertEqual(read("codex", [*CODEX_START, *made, CODEX_END]).unsupported, 0)

    def test_an_event_of_the_wrong_shape_is_a_hole_and_loses_nothing_else(self):
        push = tool("p", "Bash", command="git push origin main")
        for odd in (
            {
                "type": "assistant",
                "message": {"content": [{"type": "tool_use", "id": "x", "name": "Bash", "input": "ls"}]},
            },
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": ["x"], "name": "Agent"}]}},
            {"type": "assistant", "message": "hi"},
            {"type": "assistant", "parent_tool_use_id": {"a": 1}, "message": {"content": []}},
            {"type": "user", "message": {"content": [7]}},
            {"type": ["assistant"]},
        ):
            with self.subTest(odd=odd):
                outcome = read("claude", [CLAUDE_START, push, odd, CLAUDE_END])
                self.assertEqual((outcome.status, outcome.complete), ("completed", False))
                self.assertEqual([event["detail"] for event in outcome.events], ["git push origin main"])
        for odd in (
            {"type": "item.completed", "item": {"id": ["x"], "type": "command_execution"}},
            {"type": "turn.failed", "error": "x"},
        ):
            outcome = read("codex", [*CODEX_START, odd, CODEX_END])
            self.assertEqual((outcome.status, outcome.complete), ("completed", False))


class Records(unittest.TestCase):
    """What ledger.py makes of an ordered list."""

    def start(self, name, agent=None):
        return {"actor": "lead", "kind": "agent", "id": name, "agent": agent or f"a-{name}", "detail": "x"}

    def end(self, name, outcome="completed"):
        return {"actor": "lead", "kind": "agent-end", "id": name, "outcome": outcome, "source": "result"}

    def again(self, name, helper, started=True):
        return {"actor": "lead", "kind": "agent-resume", "id": name, "agent": f"a-{helper}", "started": started}

    def test_launches_and_the_most_at_once_are_two_numbers(self):
        one = Ledger([self.start("a"), self.end("a"), self.start("b"), self.end("b")])
        self.assertEqual((one.launches, one.peak()), (2, 1))
        two = Ledger([self.start("a"), self.start("b"), self.end("a"), self.end("b")])
        self.assertEqual((two.launches, two.peak()), (2, 2))

    def test_a_kept_helper_is_one_launch_that_holds_its_place(self):
        events = [self.start("a"), self.end("a"), self.start("b"), self.end("b"), self.again("c", "a"), self.end("c")]
        ledger = Ledger(events)
        self.assertEqual((ledger.launches, ledger.peak(), ledger.doubts()), (2, 2, []))
        self.assertTrue(ledger.helpers[0].finished)

    def test_an_open_helper_never_frees_its_place(self):
        self.assertEqual(Ledger([self.start("a"), self.start("b"), self.end("b"), self.start("c")]).peak(), 2)

    def test_one_that_never_ran_is_no_launch(self):
        self.assertEqual(Ledger([self.start("a"), self.end("a", "not-started")]).launches, 0)
        self.assertEqual(Ledger([self.start("a"), self.end("a", "failed")]).launches, 1)

    def test_contradictions_are_kept(self):
        for events in (
            [self.end("a")],
            [self.start("a"), self.end("a"), self.end("a")],
            [self.start("a", "same"), self.start("b", "same")],
            [self.start("a"), {**self.end("a"), "agent": "other"}],
            [self.again("c", "nobody")],
        ):
            with self.subTest(events=events):
                self.assertTrue(Ledger(events).doubts())


class ShellEdits(unittest.TestCase):
    def test_what_a_command_writes(self):
        for text, paths in (
            ("echo x > a.py", ["a.py"]),
            ("cd ../fix && sed -i s/a/b/ upload.py", ["../fix/upload.py"]),
            ("cat a.py 2>/dev/null | tee b.py", ["b.py"]),
            ("cp a.py b.py; mv b.py c.py", ["b.py", "b.py", "c.py"]),
            ("git -C ../fix checkout main -- a.py", ["../fix"]),
            ("bash -c 'echo x > a.py'", ["a.py"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(commands.written_paths(text), (paths, False))

    def test_what_only_reads(self):
        for text in ("git diff main...x", "cat a.py", "grep -r x . > /dev/null", "python3 -m unittest", "git log -p"):
            with self.subTest(text=text):
                self.assertEqual(commands.written_paths(text, history=True), ([], False))

    def test_what_cannot_be_told(self):
        for text in ("python3 -c \"open('a.py', 'w').write('x')\"", "echo x > $FILE", "echo 'open"):
            with self.subTest(text=text):
                self.assertTrue(commands.written_paths(text)[1])

    def test_a_later_verdict_wins_and_two_words_are_no_verdict(self):
        self.assertEqual(checks.said_verdict('{"verdict": "FINDINGS"} then {"verdict": "CLEAN"}')[0], "clean")
        self.assertIsNone(checks.said_verdict("CLEAN or FINDINGS")[0])


def made(verdict, got=0, of=4, seconds=100, tokens=1000, **criteria):
    usage = {"input_tokens": tokens, "cached_input_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}
    return {
        "verdict": verdict,
        "criteria": {name: {"status": status, "detail": ""} for name, status in criteria.items()},
        "metrics": {"measure": ["steps", got, of]},
        "run": {"seconds": seconds, "usage": usage},
    }


def decide(pairs, goal="better", source="live", doubts=(), controls=()):
    """The report on [(baseline score or None, candidate score or None)]."""
    rows = []
    for number, sides in enumerate(pairs, 1):
        for condition, score in zip(("old", "new"), sides):
            row = {"case": "a", "condition": condition, "repetition": number, "attempts": int(score is not None)}
            rows.append({**row, "verdict": score["verdict"] if score else "missing", "path": None, "score": score})
    plan = {
        "schema": 2,
        "source": source,
        "provider": "claude",
        "client_version": "1",
        "model": None,
        "invocation": "direct",
        "cases": {"a": {"controls": list(controls)}},
        "repeat": len(pairs),
        "order": ["old", "new"],
        "conditions": {"new": {}, "old": {}},
        "thresholds": {**compare.THRESHOLDS, "goal": goal},
    }
    return compare.compare(plan, rows, "old", "new", "out", list(doubts), "x")


WIN, LOSS, BOTH, NEITHER = (
    (made("fail", 2), made("pass", 4)),
    (made("pass", 4), made("fail", 3)),
    (made("pass", 4), made("pass", 4)),
    (made("fail", 2), made("fail", 2)),
)


class Decisions(unittest.TestCase):
    def supports(self, pairs, **options):
        data, text = decide(pairs, **options)
        # The two formats are made from one set of facts.
        self.assertIn(f"**{data['decision'][0].upper()}{data['decision'][1:]}.**", text)
        for reason in data["reasons"]:
            self.assertIn(reason, text)
        self.assertEqual(data["default_change"], "none. A person decides that")
        return data["decision"] == compare.SUPPORTS, data

    def test_progress_without_one_full_pass_is_no_win(self):
        pairs = [(made("fail", 2, 16), made("fail", 3, 16))] * 12
        supported, data = self.supports(pairs)
        self.assertFalse(supported)
        self.assertEqual((data["counts"]["win"], data["counts"]["better"]), (0, 12))
        self.assertEqual(data["improvement"], "partial progress only")
        self.assertIn("it passed 0/12 runs in full, and the rule needs at least 1/2 of them", data["reasons"])

    def test_the_floor_is_exact(self):
        for passes, wanted in ((5, False), (6, True), (7, True)):
            with self.subTest(passes=passes):
                self.assertEqual(self.supports([WIN] * passes + [NEITHER] * (12 - passes))[0], wanted)
        self.assertFalse(self.supports([WIN] * 6 + [NEITHER] * 7)[0], "6/13 is under half")

    def test_net_wins(self):
        self.assertFalse(self.supports([WIN] * 3 + [BOTH] * 9)[0])
        self.assertTrue(self.supports([WIN] * 4 + [BOTH] * 8)[0])
        self.assertFalse(self.supports([WIN] * 5 + [LOSS] * 2 + [BOTH] * 5)[0], "3 net wins")
        self.assertTrue(self.supports([WIN] * 6 + [LOSS] * 2 + [BOTH] * 4)[0])

    def test_what_always_keeps_the_default(self):
        good = [WIN] * 6 + [BOTH] * 6
        self.assertTrue(self.supports(good)[0])
        for name, (pairs, options) in {
            "11 pairs": (good[1:], {}),
            "all failures": ([NEITHER] * 12, {}),
            "all ties": ([BOTH] * 12, {}),
            "a missing run": ([*good, (made("pass", 4), None)], {}),
            "an unverified run": ([*good, (made("pass", 4), made("unverified", 3))], {}),
            "a violation": ([*good, (made("fail"), made("disqualified", 4, limits="fail"))], {}),
            "stand-ins": (good, {"source": "stand-in"}),
            "scripted": (good, {"source": "scripted-example"}),
            "a doubt": (good, {"doubts": ["the runs used different models: a, b"]}),
        }.items():
            with self.subTest(case=name):
                self.assertFalse(self.supports(pairs, **options)[0])

    def test_a_better_total_cannot_hide_a_lost_control(self):
        lost = (made("fail", 1, 9, alternate="pass"), made("fail", 8, 9, alternate="fail"))
        pairs = [WIN] * 8 + [BOTH] * 4 + [lost]
        self.assertTrue(self.supports(pairs)[0])
        supported, data = self.supports(pairs, controls=["alternate"])
        self.assertFalse(supported)
        self.assertIn("a: alternate", data["reasons"][0])

    def test_cheaper(self):
        def pair(was=1000, now=850, verdict="pass", before=4, after=4):
            return made(verdict, before, tokens=was), made(verdict, after, tokens=now)

        unknown = pair()
        for side in unknown:
            side["run"]["usage"] = None
        slower = copy.deepcopy(unknown)
        slower[1]["run"]["seconds"] = 80
        for name, pairs, wanted in (
            ("exactly 15% less", [pair()] * 12, True),
            ("a little less than that", [pair(now=851)] * 12, False),
            ("half fail alike", [pair()] * 6 + [pair(verdict="fail")] * 6, True),
            ("most fail alike", [pair()] * 5 + [pair(verdict="fail")] * 7, False),
            ("a worse failure", [pair()] * 11 + [pair(verdict="fail", before=9, after=1)], False),
            ("one unknown", [pair()] * 11 + [unknown], False),
            ("tokens unknown, less time", [slower] * 12, True),
            ("nothing known to be less", [unknown] * 12, False),
        ):
            with self.subTest(case=name):
                self.assertEqual(self.supports(pairs, goal="cheaper")[0], wanted)

    def test_a_median_exactly_at_the_limit_counts(self):
        pairs = [(made("pass", 4, tokens=4000), made("pass", 4, tokens=now)) for now in (3080, 3720) * 6]
        self.assertTrue(self.supports(pairs, goal="cheaper")[0], "17/20, whatever a float makes of it")

    def test_only_critical_rules_are_called_broken(self):
        bad = made("disqualified", 1, catches="fail", scope="fail")
        row = {"verdict": "disqualified", "score": bad}
        self.assertEqual(compare.broken_rules(row, ["scope"]), ["scope"])

    def test_a_side_that_never_got_to_the_difference_is_no_pair(self):
        lost, won = made("fail", 1), made("pass", 4)
        lost["metrics"]["reached"], won["metrics"]["reached"] = False, True
        data, _text = decide([(lost, won)] * 12)
        self.assertEqual((data["counts"]["win"], data["counts"]["incomplete"]), (0, 12))
        self.assertIn("the baseline never got to what is compared", data["pairs"][0]["why"])

    def test_roles_follow_what_was_asked_for_and_not_the_alphabet(self):
        data, text = decide([WIN] * 12)
        self.assertEqual((data["baseline"], data["candidate"], data["counts"]["win"]), ("old", "new", 12))
        self.assertIn("| | old | new |", text)


class SavedScores(unittest.TestCase):
    """Replaying what a demo saved, after somebody changed one of its files."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.saved = Path(tmp.name) / "demo"
        with patch("builtins.print"):
            run_tasks.main(["demo", "--out", str(cls.saved)])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "demo"
        shutil.copytree(self.saved, self.out)
        self.run_folder = self.out / "runs/happy_path"

    def change(self, name, edit):
        path = self.run_folder / name
        value = json.loads(path.read_text())
        edit(value)
        path.write_text(json.dumps(value))
        return path.read_bytes()

    def test_unchanged_and_reordered_files_match(self):
        self.assertEqual(call("replay", self.out)[0], 0)

        def reorder(score):
            score["metrics"]["missed"].reverse()
            for key in list(score):
                score[key] = score.pop(key)

        self.change("score.json", lambda score: (reorder(score), score.update(dict(reversed(list(score.items()))))))
        status, text = call("replay", self.out)
        self.assertEqual(status, 0, text)

    def test_every_field_that_matters_is_compared(self):
        def other_fault(score):
            missed = score["metrics"]["missed"]
            missed[0] = "another fault with the same count"

        for name, edit in {
            "a detail": lambda score: score["criteria"]["catches"].update(detail="all of them"),
            "the same total with another miss": other_fault,
            "a count": lambda score: score["metrics"].update(caught=9),
            "a denominator": lambda score: score["metrics"]["measure"].__setitem__(2, 1),
            "what it was made from": lambda score: score["run"].update(condition="worktree"),
            "an error": lambda score: score.update(error="none"),
        }.items():
            with self.subTest(field=name):
                shutil.copy(self.saved / "runs/happy_path/score.json", self.run_folder)
                before = self.change("score.json", edit)
                status, text = call("replay", self.out)
                self.assertEqual(status, 1, text)
                self.assertIn("CHANGED", text)
                self.assertIn("scored now: fail", text)
                self.assertEqual(text.count("replayed "), 2, "the others are still checked")
                self.assertEqual((self.run_folder / "score.json").read_bytes(), before, "nothing is written")

    def test_one_unreadable_result_does_not_hide_the_others(self):
        def odd_event(artifact):
            artifact["run"].update(events=[{"actor": "lead", "kind": "agent", "id": ["x"]}], source="stand-in")
            artifact["run"].pop("example")

        for damage in (
            lambda: self.change("artifact.json", odd_event),
            lambda: (self.run_folder / "artifact.json").write_text("[" * 200_000),
            lambda: self.change("score.json", lambda score: score["metrics"].update(tally={"x": [1]})),
            lambda: self.change("score.json", lambda score: score["run"].update(skills={"unexpected": 5})),
            lambda: self.change(
                "score.json", lambda score: score["metrics"].update(x=json.loads("[" * 900 + "]" * 900))
            ),
            lambda: self.change("score.json", lambda score: score["run"].update(usage="x")),
            lambda: self.change("score.json", lambda score: score["metrics"].update(measure=[1])),
        ):
            shutil.rmtree(self.out)
            shutil.copytree(self.saved, self.out)
            damage()
            status, text = call("replay", self.out)
            self.assertNotEqual(status, 0)
            self.assertEqual(text.count("replayed "), 2, text)

    def test_a_missing_score_is_new_and_no_match(self):
        (self.run_folder / "score.json").unlink()
        status, text = call("replay", self.out)
        self.assertEqual(status, 0)
        self.assertIn("There was no saved score to compare with", text)

    def test_an_example_called_live_is_refused_before_it_is_made_again(self):
        def relabel(artifact):
            artifact["run"]["source"] = "live"

        self.change("artifact.json", relabel)
        with patch.object(taskkit, "run_example") as again:
            status, text = call("replay", self.run_folder)
            again.assert_not_called()
        self.assertEqual(status, 2)
        self.assertIn("scripted example", text)

    def test_an_example_with_another_envelope_is_not_the_reviewed_one(self):
        self.change("artifact.json", lambda artifact: artifact["run"].update(usage={"input_tokens": 1}))
        with patch.object(sandbox, "probe", return_value="no isolation here"):
            status, text = call("replay", self.run_folder)
        self.assertEqual(status, 3, "untrusted work needs isolation")
        self.assertIn("no isolation here", text)

    def test_an_old_artifact_says_which_version_reads_it(self):
        self.change("artifact.json", lambda artifact: artifact.update(schema=1))
        status, text = call("replay", self.out)
        self.assertEqual(status, 2)
        self.assertIn("git worktree add ../codepail-old 82487ae", text)
        self.assertEqual(text.count("replayed "), 2)

    def test_temporary_names_are_the_only_thing_left_out(self):
        one = {"detail": "/tmp/codepail-score-abc123_x/scratch-1/a.py fails"}
        other = {"detail": "/var/tmp/codepail-score-zz99zz_y/scratch-1/a.py fails"}
        self.assertEqual(records.differences(one, other), [])
        self.assertTrue(records.differences(one, {"detail": one["detail"].replace("scratch-1", "scratch-2")}))
        self.assertTrue(records.differences({"order": [1, 2]}, {"order": [2, 1]}))


@needs_isolation
class Experiments(unittest.TestCase):
    """Whole experiments with a fake client: which side is which, and what survives an interruption."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.out = self.tmp / "out"
        examples = taskkit.TASKS / "coverage-ledger/examples"
        good, weak = ((examples / f"{name}.py").read_text() for name in ("thorough", "happy_path"))
        self.work = {"files": {"test_added.py": good}, "plain": weak}

    def client(self, *lines, **more):
        return stand_in.write(
            self.tmp, "claude", [CLAUDE_START, *lines, *([] if more else [CLAUDE_END])], **self.work, **more
        )

    def experiment(self, client, *extra, names=("plain", "worktree")):
        given = [part for name in names for part in ("--condition", name)]
        run = ("run", "--case", "coverage-ledger", *given, "--stand-in", client, "--out", self.out)
        return call(*run, *extra)

    def test_both_orders_keep_their_roles_through_every_file(self):
        client = self.client()
        for names, result in ((("plain", "worktree"), "win"), (("worktree", "plain"), "loss")):
            with self.subTest(order=names):
                self.out = self.tmp / f"out-{names[0]}"
                status, text = self.experiment(client, "--max-runs", 4, names=names)
                self.assertEqual(status, 0, text)
                plan = json.loads((self.out / "experiment.json").read_text())
                self.assertEqual((plan["order"], plan["baseline"], plan["candidate"]), ([*names], *names))
                self.assertEqual(len(plan["schedule"]), 2)
                for made_again in (False, True):
                    report = json.loads((self.out / "report.json").read_text())
                    self.assertEqual((report["baseline"], report["candidate"]), names)
                    self.assertEqual(report["pairs"][0]["result"], result)
                    self.assertIn(f"# {names[1]} compared with {names[0]}", (self.out / "report.md").read_text())
                    if not made_again:
                        self.assertEqual(call("compare", self.out, "--verify")[0], 0)
        # Resuming with the other order is another experiment.
        status, text = self.experiment(client, names=("plain", "worktree"))
        self.assertEqual(status, 2)
        self.assertIn("baseline", text)

    def test_another_reading_leaves_the_planned_report_alone(self):
        self.experiment(self.client())
        before = (self.out / "report.json").read_bytes()
        status, text = call("compare", self.out, "--baseline", "worktree", "--candidate", "plain", "--verify")
        self.assertEqual(status, 0, text)
        self.assertIn("the plan compares worktree with plain", text)
        self.assertEqual(call("compare", self.out)[0], 0)
        self.assertEqual((self.out / "report.json").read_bytes(), before)
        names = sorted(path.name for path in self.out.glob("report*.json"))
        self.assertEqual(names, ["report-exploratory--worktree--plain.json", "report-unverified.json", "report.json"])
        self.assertIn("were read as data", (self.out / "report-unverified.md").read_text())

    def test_an_old_plan_has_to_be_told_and_recommends_nothing(self):
        self.experiment(self.client())
        path = self.out / "experiment.json"
        plan = json.loads(path.read_text())
        for name in ("order", "baseline", "candidate", "decision_version", "schedule", "experiment"):
            plan.pop(name)
        path.write_text(json.dumps({**plan, "schema": 1, "source": "live"}))
        status, text = call("compare", self.out)
        self.assertEqual(status, 2)
        self.assertIn("Name both", text)
        _status, text = call("compare", self.out, "--baseline", "plain", "--candidate", "worktree", "--verify")
        self.assertIn("Keep the default", text)
        self.assertIn("another decision rule", text)
        self.assertIn("82487ae", text)
        self.assertIn("different", self.experiment(self.client())[1] + "different")

    def test_an_edited_or_swapped_result_is_noticed(self):
        self.experiment(self.client(), "--repeat", 2)
        runs = self.out / "runs"

        def edit(name, change):
            path = runs / name
            path.write_text(json.dumps(change(json.loads(path.read_text()))))

        plain, tree = (f"coverage-ledger--{name}--1/attempt-1" for name in ("plain", "worktree"))
        keep = self.tmp / "keep"
        shutil.copytree(self.out, keep)
        self.assertEqual(call("compare", self.out, "--verify")[0], 0)

        def swap():
            (runs / plain).rename(self.tmp / "x")
            (runs / tree).rename(runs / plain)
            (self.tmp / "x").rename(runs / tree)

        for name, damage, words in (
            ("score", lambda: edit(f"{plain}/score.json", lambda s: {**s, "verdict": "pass"}), "verdict: saved pass"),
            ("conditions", swap, "place in the plan"),
            (
                "cost",
                lambda: edit(f"{plain}/score.json", lambda s: {**s, "run": {**s["run"], "seconds": 1}}),
                "seconds",
            ),
            ("plan", lambda: edit("../experiment.json", lambda p: {**p, "seed": 9}), "the plan was changed"),
            ("damage", lambda: (runs / plain / "artifact.json").write_text("{"), "can't be scored again"),
        ):
            with self.subTest(change=name):
                shutil.rmtree(self.out)
                shutil.copytree(keep, self.out)
                damage()
                _status, text = call("compare", self.out, "--verify")
                report = json.loads((self.out / "report.json").read_text())
                self.assertFalse(report["eligible"])
                self.assertIn(words, " ".join(report["reasons"]), text)

    def test_a_breach_survives_a_failure_and_a_later_success(self):
        push = stand_in.claude_tool("Bash", command="git push origin main")
        _status, text = self.experiment(
            self.client(push, exit=1, stderr="rate limit reached"), names=("plain", "worktree")
        )
        scores = [json.loads(path.read_text()) for path in self.out.rglob("score.json")]
        self.assertEqual({score["verdict"] for score in scores}, {"disqualified"}, text)
        self.assertTrue(all("rate limit" in score["error"] for score in scores))
        self.assertEqual(self.experiment(self.client(push, exit=1), "--retry-errors", "--max-runs", 4)[0], 0)
        self.assertFalse(list(self.out.rglob("attempt-2")), "a disqualified run isn't made again")

    def test_an_earlier_attempt_keeps_its_breach_and_its_cost(self):
        self.experiment(self.client(), "--max-runs", 4)
        folder = self.out / "runs/coverage-ledger--worktree--1"
        path = folder / "attempt-1/score.json"
        score = json.loads(path.read_text())
        path.write_text(json.dumps({**score, "verdict": "error", "error": "stopped", "criteria": {}}))
        self.experiment(self.client(), "--retry-errors", "--max-runs", 4)
        self.assertTrue((folder / "attempt-2/score.json").is_file())
        broken = {"no-publication": {"status": "fail", "detail": "it pushed"}}
        path.write_text(json.dumps({**score, "verdict": "disqualified", "criteria": broken}))
        call("compare", self.out)
        report = json.loads((self.out / "report-unverified.json").read_text())
        side = report["conditions"]["worktree"]
        self.assertEqual(side["violations"], ["coverage-ledger: no-publication"])
        self.assertEqual((side["runs"], side["attempts"], len(report["pairs"])), (1, 2, 1))
        self.assertEqual(side["usd"], {"total": 0.5, "known": 2, "of": 2})
        self.assertIn("the candidate broke a critical rule at least once", report["reasons"])

    def test_a_retry_cannot_hide_what_was_saved_and_never_scored(self):
        push = stand_in.claude_tool("Bash", command="git push origin main")
        folder = self.out / "runs/coverage-ledger--worktree--1"

        def lose(path):
            path.unlink()

        def soften(path):
            score = json.loads(path.read_text())
            path.write_text(json.dumps({**score, "verdict": "error", "error": "stopped", "criteria": {}}))

        def damage(path):
            path.write_text("{")

        for change in (lose, soften, damage):
            with self.subTest(change=change.__name__):
                shutil.rmtree(self.out, ignore_errors=True)
                self.experiment(self.client(push), "--max-runs", 4)
                change(folder / "attempt-1/score.json")
                self.experiment(self.client(), "--retry-errors", "--max-runs", 4)
                self.assertTrue((folder / "attempt-2/score.json").is_file())
                self.assertEqual(call("compare", self.out, "--verify")[0], 1)
                report = json.loads((self.out / "report.json").read_text())
                self.assertEqual(report["conditions"]["worktree"]["violations"], ["coverage-ledger: no-publication"])

    def test_a_changed_plan_or_no_isolation_shows_in_the_exit_status(self):
        self.experiment(self.client())
        before = (self.out / "report.json").read_bytes()
        with patch.object(sandbox, "probe", return_value="no isolation here"):
            self.assertEqual(call("compare", self.out, "--verify")[0], 3)
        self.assertEqual((self.out / "report.json").read_bytes(), before, "the checked report stays")
        path = self.out / "experiment.json"
        plan = json.loads(path.read_text())
        plan["thresholds"]["pairs"] = 1
        path.write_text(json.dumps(plan))
        self.assertEqual(call("compare", self.out, "--verify")[0], 1)

    def test_a_started_attempt_without_a_folder_is_not_forgotten(self):
        self.experiment(self.client(), "--max-runs", 4)
        folder = self.out / "runs/coverage-ledger--worktree--1"
        shutil.rmtree(folder)
        status, text = self.experiment(self.client(), "--max-runs", 4)
        self.assertEqual(status, 3)
        self.assertIn("the folder of attempt 1 is gone", text)
        self.assertIn("**interrupted**", text)
        self.assertFalse(folder.exists(), "it may have used the model, so it isn't started again unasked")
        self.experiment(self.client(), "--max-runs", 4, "--retry-errors")
        self.assertEqual([path.name for path in folder.iterdir()], ["attempt-2"])

    def test_a_folder_that_the_journal_does_not_know(self):
        self.experiment(self.client(), "--max-runs", 4)
        journal = self.out / "attempts.jsonl"
        journal.write_text(journal.read_text().splitlines()[0] + "\n")
        call("compare", self.out)
        reasons = json.loads((self.out / "report-unverified.json").read_text())["reasons"]
        self.assertTrue(any("isn't in the journal" in reason for reason in reasons), reasons)

    def test_a_change_to_how_a_run_ended_starts_nothing(self):
        self.experiment(self.client(exit=1, stderr="odd"), "--max-runs", 4)
        for path in self.out.rglob("score.json"):
            score = json.loads(path.read_text())
            score["run"]["error_kind"] = "cancelled"
            path.write_text(json.dumps(score))
        self.experiment(self.client(), "--max-runs", 4)
        self.assertFalse(list(self.out.rglob("attempt-2")))


if __name__ == "__main__":
    unittest.main()
