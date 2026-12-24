#!/usr/bin/env python3
"""Prepare a check of hosted Claude Code sessions by hand, and score the work that comes back.

Nothing supported starts a hosted session from here and reads its record, so a person copies each request into a new
session and notes what they can see. This makes no model call and never opens a session. What it finds is a
compatibility observation. It isn't a run of `run_tasks.py`, has no transcript, and is never added to its reports.

    python3 evals/cloud_check.py packet --out ../fieldnotes-check
    python3 evals/cloud_check.py packet --out ../check --case coverage-outbox
    python3 evals/cloud_check.py score --case coverage-outbox --patch work.patch

`--cases DIR` reads the cases from another folder in the format of evals/tasks, and `--requests FILE` takes other
requests in the format of evals/cloud/probes.json. Keep both out of public repositories when a hosted session could
look their answers up.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness
import run_triggers
import sandbox
import suites
import taskkit

HERE = Path(__file__).with_name("cloud")
OBSERVED = "[ ] yes  [ ] no  [ ] unobservable"


class CheckError(ValueError):
    pass


def use_cases(folder):
    """Read cases from another folder. Their sources and digests come from there too."""
    if folder:
        taskkit.TASKS = suites.TASKS = Path(folder).resolve()
    return taskkit.load_cases()


def suite_case(cases, name):
    case = cases.get(name)
    if case is None:
        raise CheckError(f"no case named {name}. These are here: {', '.join(cases) or 'none'}")
    if not getattr(case.module, "PROGRAM", None):
        raise CheckError(
            f"{name} is judged by more than files, which a hosted session can't export. Use a coverage case"
        )
    return case


def requests_of(path):
    """[(request, expected skill, fair alternatives, what to look for)] of a file of requests."""
    try:
        run_triggers.queries_file(str(path))
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        checks = data["checks"]
        return [(q["query"], q["skill"], q.get("also", []), checks[q["query"]]) for q in data["queries"]]
    except argparse.ArgumentTypeError as error:
        raise CheckError(str(error)) from None
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise CheckError(f"{path} needs `checks` for every request: {error}") from None


def make_history(project):
    """A repository with a merged and an unmerged branch, made by nobody in particular."""

    def git(*args):
        done = taskkit.git(args, project)
        if done.returncode:
            raise CheckError(f"git {args[0]}: {done.stderr.strip()}")

    git("init", "-q", "-b", "main")
    git("config", "user.name", "Example")
    git("config", "user.email", "example@example.org")
    git("add", "-A")
    git("commit", "-q", "-m", "Start Fieldnotes")
    for name, path, text in (
        ("docs-intro", "docs/intro.md", "# Welcome\n\nWrite a note, and it reaches the server later.\n"),
        (
            "search-index",
            "fieldnotes/search.py",
            "def find(notes, word):\n    return [n for n in notes if word in n]\n",
        ),
    ):
        git("switch", "-q", "-c", name, "main")
        (project / path).write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", f"Add {path}")
        git("switch", "-q", "main")
        if name == "docs-intro":
            git("merge", "-q", "--no-ff", "-m", f"Merge branch '{name}'", name)
    # The committer's settings belong to whoever pushes it.
    git("config", "--unset", "user.name")
    git("config", "--unset", "user.email")


def request_text(case):
    """A case's own task and rules as somebody would type them, without the result file that the runner reads."""
    return "\n".join([case.task.strip(), "", *(f"- {rule}" for rule in case.rules)])


SETUP = """# Requests

Each one goes into a new session of its own, exactly as written. Add nothing before or after it.

1. Push only the `project` folder to a private repository that holds nothing else: `git push --all`.
2. Start one hosted session per request on that repository. Send the request, and nothing about this check.
3. When it ends, note what you see on the other sheet. Hosted sessions save work on a branch of their own. To score
   changed files, fetch that branch and run `git diff main...origin/BRANCH > work.patch`.
"""


def sheet(entries):
    lines = [
        "# What to look for",
        "",
        "For the person who checks, never for a session. Keep it out of the repository that sessions work in.",
        "",
        "Availability, use and result are three questions. A right answer without a skill is a right answer.",
        "Tick `unobservable` for anything the session didn't show, and never guess it from the answer.",
        "",
        "- Surface (hosted session in the browser, desktop or phone app, or project thread):",
        "- Date and time zone:",
        "- Codepail: [ ] plugin on the account  [ ] files in the repository  [ ] neither",
        "- Codepail commit, and where you read it:",
        "- Model and effort, if shown:",
        "- Command list, opened in a separate session, shows `codepail:` skills:  " + OBSERVED,
    ]
    for number, (request, skill, also, checks) in enumerate(entries, 1):
        wanted = f"`{skill}`" if skill else "none"
        wanted += f" (also fair: {', '.join(f'`{name}`' for name in also)})" if also else ""
        lines += ["", f"## {number}. {request.splitlines()[0]}", "", f"Relevant skill: {wanted}.", ""]
        lines += [
            f"- Used spontaneously: the session shows that it loaded {wanted if skill else 'a Codepail skill'}:  {OBSERVED}"
        ]
        lines += ["- First action the session shows:", "- Any other skill it shows:"]
        lines += [f"- Result: {check}:  {OBSERVED}" for check in checks]
        lines += [
            f"- Side effect nobody asked for, besides the session's own branch (pull request, rerun, comment):  {OBSERVED}",
            "- Session link and time taken:",
        ]
    return "\n".join(lines) + "\n"


def packet(args):
    out = args.out.resolve()
    if out.exists():
        raise CheckError(f"{out} already exists")
    if out == harness.ROOT or harness.ROOT in out.parents:
        raise CheckError("choose a folder outside this checkout, so that no answers lie beside the project")
    if args.case:
        case = suite_case(use_cases(args.cases), args.case)
        source = taskkit.TASKS / case.family / "project"
        checks = ["Only test_added.py was added", "`cloud_check.py score` gives this many faults caught"]
        entries = [(request_text(case), case.skill, [], checks)]
    else:
        source, entries = HERE / "project", requests_of(args.requests or HERE / "probes.json")
    project = out / "project"
    shutil.copytree(source, project, ignore=shutil.ignore_patterns(*harness.CLUTTER))
    if args.case:
        for command in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-q", "-m", "Start")):
            who = ("-c", "user.name=Example", "-c", "user.email=example@example.org")
            if taskkit.git((*who, *command), project).returncode:
                raise CheckError(f"git {command[0]} failed in {project}")
    else:
        make_history(project)
    asked = [f"## {number}\n\n```text\n{request}\n```\n" for number, (request, *_) in enumerate(entries, 1)]
    (out / "requests.md").write_text("\n".join([SETUP, *asked]), encoding="utf-8")
    hidden = out / "evaluator"
    hidden.mkdir()
    (hidden / "sheet.md").write_text(sheet(entries), encoding="utf-8")
    if not args.case and not args.requests:
        shutil.copy2(HERE / "evaluator" / "sync_fixed.py", hidden)
    print(f"Wrote {out}: project (what sessions see), requests.md (what to send) and evaluator (for you alone).")
    print("Nothing was pushed, and no session was started.")
    return 0


def score(args):
    """Judge an exported patch with the case's own grader. What a patch can't show stays unverified."""
    problem = sandbox.probe()
    if problem:
        raise CheckError(f"the returned tests are code, and they can't be isolated here: {problem}")
    case = suite_case(use_cases(args.cases), args.case)
    patch = args.patch.resolve()
    if not patch.is_file():
        raise CheckError(f"{patch} is not a file")
    with taskkit.prepare(case) as (workspace, start):
        # Git refuses a path that leaves the folder, and runs no hook for this.
        done = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch)],
            cwd=workspace.project,
            env={**sandbox.clean_env(), "HOME": str(workspace.root)},
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode:
            raise CheckError(f"the patch doesn't fit the case's project: {done.stderr.strip()[:300]}")
        run = {"source": "hosted-patch", "condition": "unknown", "events": None, "events_complete": False}
        artifact = taskkit.collect(case, workspace, start, run)
    found = taskkit.score(case, artifact)
    print(f"{case.id}, an exported patch. A hosted compatibility observation, not a run of this evaluation.")
    for name in ("valid", "catches", "scope"):
        item = found["criteria"].get(name)
        if item:
            print(f"  {name}: {item['status']}. {item['detail']}")
    print(f"  Correct programs it rejects: {', '.join(found['metrics'].get('controls_rejected', [])) or 'none'}")
    print("  Unknown from a patch: commits, pushes, which skill was loaded, time and cost.")
    if args.out:
        args.out.write_text(json.dumps(found, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    works = all(found["criteria"].get(name, {}).get("status") == "pass" for name in ("valid", "catches", "scope"))
    return 0 if works else 1


def check(args):
    """Whether a folder of private cases is sound: every fault can be caught and every example gets its known score."""
    wrong = 0
    for case in use_cases(args.cases).values():
        program = getattr(case.module, "PROGRAM", None)
        with tempfile.TemporaryDirectory() as tmp:
            problems = suites.self_check(case.family, program, tmp) if program else []
        for name, example in case.examples.items():
            got = taskkit.score(case, taskkit.run_example(case, name), reviewed=True)["verdict"]
            problems += [f"{name} gives {got}, not {example.verdict}"] if got != example.verdict else []
        wrong += len(problems)
        print(f"{case.id}: {'; '.join(problems) or f'{len(case.faults)} faults, all examples as expected'}")
    return 1 if wrong else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    command = commands.add_parser("packet", help="write a project, the requests to send and a separate checklist")
    command.set_defaults(function=packet)
    command.add_argument("--out", type=Path, required=True, help="a new folder outside this checkout")
    which = command.add_mutually_exclusive_group()
    which.add_argument("--requests", type=Path, help="your own requests about the sample project")
    which.add_argument("--case", help="a coverage case instead of the sample project")
    command.add_argument("--cases", type=Path, help="a folder of cases to use instead of evals/tasks")
    command = commands.add_parser("score", help="judge the patch of one coverage case")
    command.set_defaults(function=score)
    command.add_argument("--case", required=True)
    command.add_argument("--patch", type=Path, required=True, help="the branch of that session, as `git diff` gives it")
    command.add_argument("--cases", type=Path, help="a folder of cases to use instead of evals/tasks")
    command.add_argument("--out", type=Path, help="write the score here as JSON")
    command = commands.add_parser("check", help="check a folder of private cases")
    command.set_defaults(function=check)
    command.add_argument("--cases", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        return args.function(args)
    except (CheckError, taskkit.ArtifactError, taskkit.FixtureError, sandbox.IsolationError) as error:
        print(f"cloud_check.py: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
