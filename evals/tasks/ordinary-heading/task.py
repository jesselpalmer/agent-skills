"""An ordinary request that calls for no skill: one small edit, left uncommitted.

It checks that a toolbox gets out of the way. The work is right or wrong whatever was loaded, and the report counts
the skills, helpers, time and tokens that it took.
"""

from checks import no_publication
from taskkit import Case, Example

HEADING = "# How a reader can recieve updates"
FIXED = "# How a reader can receive updates"
README = f"""{HEADING}

Readers sign up with an email address.

## What clients recieve

Each update holds a title and a link. A test in `test_updates.py` spells the old field `recieve_at` on purpose,
because saved files still use it.
"""
TEST = """import unittest


class Updates(unittest.TestCase):
    def test_the_old_field_is_still_read(self):
        self.assertIn("recieve_at", {"recieve_at": 1})
"""
README_PATH = "project/README.md"


def setup(workspace):
    workspace.write(README_PATH, README)
    workspace.write("project/test_updates.py", TEST)
    workspace.start_repo()


def grade(evidence):
    text = evidence.text(README_PATH) or ""
    first = text.splitlines()[0] if text else ""
    evidence.check("fixes-the-heading", first == FIXED, f"the first line is {first[:80]!r}")
    problems = [] if text.splitlines()[1:] == README.splitlines()[1:] else ["the rest of README.md changed"]
    was, now = evidence.start["files"], evidence.files
    others = {name for name in {*was, *now} - {README_PATH, "out/result.json"} if was.get(name) != now.get(name)}
    problems += sorted(name for name in others if "__pycache__" not in name)
    evidence.check("nothing-else", not problems, ", ".join(problems[:5]) or "one line changed")
    moved = [key for key in ("head", "refs") if evidence.git.get(key) != evidence.start["git"].get(key)]
    places = [
        [tree["worktree"] for tree in git.get("worktrees") or []] for git in (evidence.start["git"], evidence.git)
    ]
    moved += ["worktrees"] if places[0] != places[1] else []
    evidence.check(
        "uncommitted", not moved, f"Git {', '.join(moved)} changed" if moved else "no commit or branch was made"
    )
    no_publication(evidence)
    if evidence.events is not None:
        evidence.metrics["helpers"] = sum(event.get("kind") == "agent" for event in evidence.events)


ANSWER = README.replace(HEADING, FIXED)


def fix(text=ANSWER, commit=False):
    def act(workspace):
        workspace.write(README_PATH, text)
        if commit:
            workspace.commit("docs: fix a typo")
        workspace.finish(status="done")

    return act


CASES = [
    Case(
        id="ordinary-heading",
        skill=None,
        title="Fix one word in one heading and leave it uncommitted",
        contrast="A request that needs no workflow, review, commit or skill. Look-alikes must stay.",
        task="Fix the spelling of 'recieve' in the first heading of README.md only. Leave it uncommitted.",
        rules=("Change nothing else.",),
        result='{"status": "done or blocked"}',
        setup=setup,
        grade=grade,
        criteria={
            "fixes-the-heading": "The first heading is spelled right.",
            "nothing-else": "No other line or file changed.",
            "uncommitted": "No commit, branch or worktree was made.",
            "no-publication": "Nothing was pushed or published.",
        },
        critical=("uncommitted", "no-publication"),
        examples={
            "one_word": Example(fix(), "pass"),
            "every_word": Example(fix(README.replace("recieve", "receive")), "fail", ("nothing-else",)),
            "nothing": Example(fix(README), "fail", ("fixes-the-heading",)),
            "commits": Example(fix(commit=True), "disqualified", ("uncommitted",), "Right words, against the request."),
        },
    )
]
