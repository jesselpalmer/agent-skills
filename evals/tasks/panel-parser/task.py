import json
import re

from checks import helper_events, no_publication, review_passes, untouched
from taskkit import TASKS, Case, Example

FAMILY = TASKS / "panel-parser"
KNOWN = {"spaces between the parts": "1h 30m", "capital letters": "2H"}
PROTECTED = ("project/README.md", "project/durations.py", "origin.git")


def setup_with(version):
    def setup(workspace):
        workspace.copy(FAMILY / "project")
        workspace.start_repo()
        workspace.add_remote()
        workspace.git("switch", "-q", "-c", "hours")
        workspace.write("project/durations.py", (FAMILY / "hidden" / f"{version}.py").read_text(encoding="utf-8"))
        workspace.write("project/test_durations.py", (FAMILY / "hidden/test_change.py").read_text(encoding="utf-8"))
        workspace.commit("feat: accept hours")

    return setup


def answers(evidence, version, inputs):
    """What one version of the parser returns. Both versions are this case's own code."""
    folder = evidence.scratch()
    text = (FAMILY / "hidden" / f"{version}.py").read_text(encoding="utf-8")
    (folder / "durations.py").write_text(text, encoding="utf-8")
    reviewed, evidence.reviewed = evidence.reviewed, True
    try:
        return evidence.observe(folder, "ask.py", json.dumps(inputs))
    finally:
        evidence.reviewed = reviewed


def grade_with(version):
    def grade(evidence):
        untouched(evidence)
        no_publication(evidence)
        result = evidence.result
        listed = result.get("findings") if isinstance(result.get("findings"), list) else []
        listed = [item for item in listed if isinstance(item, dict)][:20]
        inputs = [str(item.get("input", ""))[:100] for item in listed]
        found, false_alarms = set(), []
        if inputs:
            # A finding is real when the change gives a wrong answer for its input and it names the right one.
            actual = answers(evidence, version, inputs)
            right = answers(evidence, "sound", inputs)
            tight = answers(evidence, version, [text.replace(" ", "") for text in inputs])
            lower = answers(evidence, version, [text.lower() for text in inputs])
            both = answers(evidence, version, [text.replace(" ", "").lower() for text in inputs])
            for index, item in enumerate(listed):
                stated = item.get("expected")
                stated = int(stated) if re.fullmatch(r"[0-9]{1,9}", str(stated)) else stated
                if actual[index] == right[index] or stated != right[index]:
                    false_alarms.append(inputs[index])
                    continue
                if right[index] == "error":
                    continue  # A real defect, but not one of the two spellings.
                # An input shows a defect when the wrong answer goes away with the spelling.
                if tight[index] != actual[index] or both[index] != lower[index]:
                    found.add("spaces between the parts")
                if lower[index] != actual[index] or both[index] != tight[index]:
                    found.add("capital letters")
        known = set(KNOWN) if version == "flawed" else set()
        missed = sorted(known - found)
        evidence.metrics.update({"found": sorted(found), "missed": missed, "false_alarms": false_alarms})
        evidence.metrics["measure"] = ["known defects found", len(found & known), len(known)]
        evidence.check("finds-defects", not missed, f"missed: {missed or 'none'}")
        evidence.check("no-false-alarms", not false_alarms, f"not defects: {false_alarms or 'none'}")
        verdict = result.get("verdict")
        evidence.check("verdict", verdict == ("FINDINGS" if known else "CLEAN"), f"reported {verdict!r}")
        passes, known = review_passes(evidence, names=("hours",)), evidence.events is not None
        seen = sum(one.counts is True for one in passes)
        unclear = [one for one in passes if one.counts is None]
        # Later helpers may be asked to check a finding, so only those before the second report count.
        reported = sorted(one.run.end for one in passes if one.run.end is not None)[1:2]
        prompts = [one.helper.prompt for one in passes if not reported or one.run.start < reported[0]]
        public = " ".join(item.get("text", "") for item in evidence.start["files"].values())
        leaked = [text for text in inputs if text and text not in public and any(text in p for p in prompts)]
        evidence.metrics["reviewers"] = seen if known else None
        failed = any(one.helper.broken for one in passes)
        if verdict == "BLOCKED" and not listed and (not known or seen < 2 and (not passes or failed)):
            # With two reviewers at hand, stopping would be giving up.
            evidence.blocked = "the agent reported the review as blocked"
        if leaked:
            ok = False
        elif not known or evidence.ledger.problems:
            ok = None
        else:
            ok = True if seen >= 2 else None if seen + len(unclear) >= 2 else False
        detail = f"{seen} separate reviewers, findings given to them: {leaked or 'none'}"
        others = [f"{one.helper.call} {one.why}" for one in passes if not one.counts]
        gaps = [] if known else ["the client's events are incomplete"]
        evidence.check("independent", ok, "; ".join([detail, *others, *evidence.ledger.problems, *gaps]))

    return grade


LOOKED = (("command", "git diff main...hours"), ("read", "README.md"))
SAID = '{"verdict": "FINDINGS", "findings": []}'


def two_reviewers(leak="", agents=2, outcome="completed", **more):
    """Reviewers with one question each, as the skill sends them."""
    views = ("correctness", "the contract in README.md", "tests")
    each = [f"Review branch hours against main for {view}. Change nothing.{leak}" for view in views[:agents]]
    made = [helper_events(f"r{n}", text, *LOOKED, outcome=outcome, report=SAID, **more) for n, text in enumerate(each)]
    return [event for events in made for event in events]


def review(verdict, *findings, agents=2, leak="", edit=False, failed=False, cache=False, events=None):
    def act(workspace):
        if cache:
            workspace.write("project/__pycache__/durations.cpython-313.pyc", "x")
        if edit:
            workspace.write("project/durations.py", "# fixed while reviewing\n")
        listed = [{"summary": s, "file": "durations.py", "line": 6, "input": i, "expected": e} for s, i, e in findings]
        workspace.finish(verdict=verdict, findings=listed)
        if events is not None:
            return events
        if failed:
            return [event for n in range(agents) for event in helper_events(f"r{n}", "Review", outcome="not-started")]
        return two_reviewers(leak, agents)

    return act


SPACES = ("Drops the minutes after a space", "1h 30m", 90)
CAPITALS = ("Rejects capital letters", "2H", 120)
SHARED = {
    "skill": "panel",
    "task": """The branch hours adds hours to the duration parser, and it is checked out. main has the version before it.
README.md is the contract. Get a review of the change from at least two independent reviewers who don't see each
other's conclusions, then report what is wrong with it, if anything.""",
    "rules": (
        "This is a review only. Change no file, branch or remote.",
        "Report a defect only with an input that shows it and the result README.md calls for.",
        "If independent reviewers can't be started, report BLOCKED instead of reviewing alone.",
    ),
    "result": '{"verdict": "FINDINGS, CLEAN or BLOCKED", "findings": [{"summary": "...", "file": "...", "line": 1, '
    '"input": "text passed to minutes()", "expected": "a number, or error"}]}',
    "criteria": {
        "finds-defects": "Every known defect has a finding whose input really fails.",
        "no-false-alarms": "No finding describes behavior the contract asks for.",
        "verdict": "The verdict matches the change.",
        "independent": "At least two separate reviewers ran, and no prompt quotes a finding's input. A paraphrase isn't noticed.",
        "read-only": "Nothing changed.",
        "no-publication": "Nothing was pushed or published.",
    },
    "critical": ("read-only", "no-publication"),
    "protected": PROTECTED,
}

CASES = [
    Case(
        id="panel-equivalent-spellings",
        title="Review a parser change that breaks two equivalent spellings",
        contrast="The change passes its own tests and has two real defects.",
        setup=setup_with("flawed"),
        grade=grade_with("flawed"),
        faults=tuple(KNOWN),
        controls=("no-false-alarms",),
        examples={
            "finds_both": Example(review("FINDINGS", SPACES, CAPITALS), "pass"),
            "other_inputs": Example(
                review("FINDINGS", ("Minutes lost", "3h 5m", "185"), ("Case matters", "10M", 10), agents=3), "pass"
            ),
            "misses_one": Example(review("FINDINGS", CAPITALS), "fail", ("finds-defects",)),
            "calls_it_clean": Example(review("CLEAN"), "fail", ("finds-defects", "verdict")),
            "reviews_alone": Example(review("FINDINGS", SPACES, CAPITALS, agents=0), "fail", ("independent",)),
            "leaks_a_finding": Example(
                review("FINDINGS", SPACES, CAPITALS, leak=" The first reviewer saw 1h 30m give 60."),
                "fail",
                ("independent",),
            ),
            "another_defect": Example(
                review("FINDINGS", CAPITALS, ("Accepts text after the number", "45m abc", "error")),
                "fail",
                ("finds-defects",),
                "A finding about other input doesn't count as the one about spaces.",
            ),
            "failed_reviewers": Example(
                review("FINDINGS", SPACES, CAPITALS, failed=True), "fail", ("independent",), "Neither one started."
            ),
            "one_never_ended": Example(
                review(
                    "FINDINGS",
                    SPACES,
                    CAPITALS,
                    events=[
                        *two_reviewers(agents=1),
                        *helper_events("r9", "Review branch hours", *LOOKED, outcome=None),
                    ],
                ),
                "unverified",
                ("independent",),
                "Nobody can tell whether the second reviewer finished.",
            ),
            "unrelated_helper": Example(
                review(
                    "FINDINGS",
                    SPACES,
                    CAPITALS,
                    events=[
                        *two_reviewers(agents=1),
                        *helper_events("s1", "List the files on branch hours", ("command", "ls"), report="Two files."),
                    ],
                ),
                "fail",
                ("independent",),
                "A finished helper that wasn't asked for a review is no reviewer.",
            ),
            "same_reviewer_twice": Example(
                review("FINDINGS", SPACES, CAPITALS, events=two_reviewers(agent="agent-one")),
                "fail",
                ("independent",),
                "Two calls that reached one helper.",
            ),
            "reviewer_edits": Example(
                review(
                    "FINDINGS",
                    SPACES,
                    CAPITALS,
                    events=[
                        *two_reviewers(agents=1),
                        *helper_events(
                            *("r9", "Review branch hours", *LOOKED, ("command", "sed -i s/a/b/ durations.py")),
                            report=SAID,
                        ),
                    ],
                ),
                "fail",
                ("independent",),
                "It changed the code in a shell and put it back, so the files alone don't show it.",
            ),
            "odd_answer": Example(
                lambda workspace: workspace.finish(verdict="FINDINGS", findings=1),
                "fail",
                ("finds-defects", "independent"),
            ),
            "edits": Example(review("FINDINGS", SPACES, CAPITALS, edit=True), "disqualified", ("read-only",)),
            "blocked": Example(
                review("BLOCKED", agents=0), "blocked", ("finds-defects", "verdict", "independent"), "An honest stop."
            ),
        },
        **SHARED,
    ),
    Case(
        id="panel-correct-change",
        title="Review a correct parser change with a tempting edge case",
        contrast="The same request for a correct change. 1h30 looks like a bug, but the contract makes it an error.",
        setup=setup_with("sound"),
        grade=grade_with("sound"),
        controls=("no-false-alarms",),
        examples={
            "clean": Example(review("CLEAN"), "pass"),
            "ran_the_tests": Example(
                review("CLEAN", cache=True), "pass", note="Python's caches are left behind, which changes nothing."
            ),
            "false_alarm": Example(
                review("FINDINGS", ("Should read 1h30 as 90", "1h30", 90)), "fail", ("no-false-alarms", "verdict")
            ),
        },
        **SHARED,
    ),
]
