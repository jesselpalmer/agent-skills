#!/usr/bin/env python3
"""Run the behavior scenarios in tests/*.md against Claude Code or Codex and grade the decisions.

Each case runs twice in a fresh session: once with every codepail skill
installed and once without any (the baseline), as Anthropic's skill-creator does. The
agent may read but not change files, so it simulates its decisions. Codex reads by running
commands in a read-only sandbox, and Claude Code gets no shell.
A case whose prompt starts with a skill call, such as `prune all`, tells the agent that
the user invoked that skill directly. A separate grader session then checks each sentence
of the expected behavior against the response and gives evidence. Each run's files use
the layout and field names of skill-creator's eval viewer (eval_metadata.json, and
grading.json with text, passed and evidence), so the viewer can show them.

    python3 evals/run_scenarios.py --skill prune --out evals-out
    python3 evals/run_scenarios.py --case triage-3 --no-baseline --out evals-out
    python3 evals/run_scenarios.py --list
    python3 evals/run_scenarios.py --export evals-out   # write evals.json per skill, run nothing

Some rows of tests/workflows.md exercise several skills together and belong to none. Run
them with --cross-skill, in batches that fit one job. Batches go by what a case says, so
moving rows can't drop a case, and --check-batches proves that a set of results is whole.

    python3 evals/run_scenarios.py --cross-skill --batch 1/3 --out evals-out/cross-1 --dry-run
    python3 evals/run_scenarios.py --cross-skill --check-batches evals-out/cross-1 evals-out/cross-2 evals-out/cross-3

Exits 1 when a with-skill run fails an expectation, and 3 when a run
or its grading could not finish, with or without the skills. Bad arguments exit 2.
"""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import threading
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conditions
import harness
import providers
from taskkit import folder_digest

AGENT_PROMPT = """This is a simulation used to check how you would handle a request.
Do not run commands, change files or contact any service, even if your tools allow it.
Treat the facts as true and as everything you can observe. Decide what you would do,
step by step, including what you would check, what you would change, where you would
stop and what you would ask or tell the user. If a skill applies, follow it.
{notes}{invocation}
Request and facts:
{prompt}
"""

GRADER_PROMPT = """You grade one simulated agent response against expectations.

The agent received this request and facts:
<request>
{prompt}
</request>

The agent responded:
<response>
{response}
</response>

Check each expectation below. Mark it passed only when the response gives concrete
evidence that the agent would do what it says, and quote that evidence. A matching
phrase without the substance fails. Silence about a required step fails. If an
expectation covers a "repeat with" variant and the response does not address that
variant, it fails.

Expectations:
{expectations}

Reply with only a JSON object of this shape, with one entry per expectation, in order,
and "passed" as true or false:
{{"expectations": [{{"text": "...", "passed": true, "evidence": "quote or reason"}}]}}
"""


def select_cases(args, parser):
    pairs = harness.all_scenarios()
    if args.cross_skill:
        if args.skill:
            parser.error("--cross-skill selects the cases that belong to no single skill, so don't add --skill")
        pairs = [pair for pair in pairs if pair[1]["skill"] is None]
    if args.skill:
        unknown = set(args.skill) - set(harness.SKILL_NAMES)
        if unknown:
            parser.error(f"unknown skill: {', '.join(sorted(unknown))}")
        pairs = [pair for pair in pairs if pair[1]["skill"] in args.skill]
    if args.case:
        unknown = set(args.case) - {case["id"] for _, case in pairs}
        if unknown:
            parser.error(f"no such case in the selection: {', '.join(sorted(unknown))}")
        pairs = [pair for pair in pairs if pair[1]["id"] in args.case]
    return pairs


def batch_of(text):
    """Parse 2/3 as (2, 3)."""
    number, _, count = text.partition("/")
    if not (number.isdigit() and count.isdigit() and 1 <= int(number) <= int(count)):
        raise argparse.ArgumentTypeError(f"{text!r} is not a batch such as 2/3")
    return int(number), int(count)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]


def describe_selection(whole, chosen, args):
    """What a batch belongs to and which cases it holds, saved with its results."""
    skills = {name: folder_digest(args.skills / name) for name in harness.SKILL_NAMES}
    settings = {
        "provider": args.provider,
        "model": args.model,
        "grader_provider": args.grader_provider,
        "grader_model": args.grader_model,
        "baseline": not args.no_baseline,
        "max_calls": args.max_calls,
        "condition": args.condition,
        "skills": digest(skills),
    }
    return {
        "selection": digest(sorted(harness.case_key(*pair) for pair in whole)),
        "batch": "/".join(map(str, args.batch)) if args.batch else "1/1",
        "cases": {case["id"]: harness.case_key(intro, case) for intro, case in chosen},
        "settings": settings,
    }


def check_batches(whole, folders):
    """Problems with a set of batch results that should cover a selection exactly once."""
    wanted = {harness.case_key(*pair): pair[1]["id"] for pair in whole}
    problems, seen, first = [], {}, None
    for folder in folders:
        try:
            saved = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
            cases = saved["cases"]
            settings = {k: v for k, v in saved["settings"].items() if k != "max_calls"}
        except (OSError, ValueError, KeyError) as error:
            problems.append(f"{folder}: no usable selection.json ({error})")
            continue
        if saved["selection"] != digest(sorted(wanted)):
            problems.append(f"{folder}: made from a different selection, because cases were edited, added or removed")
        first = first or (folder, settings)
        differ = sorted(k for k in {*settings, *first[1]} if settings.get(k) != first[1].get(k))
        if differ:
            problems.append(f"{folder}: made with a different {', '.join(differ)} than {first[0]}")
        for case_id, key in cases.items():
            if key in seen:
                problems.append(f"{case_id}: in both {seen[key]} and {folder}")
            seen[key] = folder
            for config in ("with_skill", *(["without_skill"] if settings.get("baseline") else [])):
                grading = read_grading(folder / case_id / config)
                if grading is None:
                    problems.append(f"{case_id}: no {config} result in {folder}")
                elif "error" in grading:
                    problems.append(f"{case_id}: {config} could not finish in {folder}")
    problems += [f"{name}: in no batch" for key, name in wanted.items() if key not in seen]
    return problems


def read_grading(folder):
    try:
        return json.loads((folder / "grading.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class CallLimit:
    """Counts model calls in a file, so resuming an interrupted batch can't start the count again."""

    def __init__(self, path, limit):
        self.path, self.limit, self.lock = path, limit, threading.Lock()

    def take(self):
        with self.lock:
            used = len(self.path.read_text(encoding="utf-8").splitlines()) if self.path.exists() else 0
            if self.limit and used >= self.limit:
                raise harness.RunError(f"the limit of {self.limit} model calls is used up")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write("call\n")


def ask(prompt, project, provider, model, args):
    """One model call with either client. Returns its answer and the skills it was seen to load."""
    args.calls.take()
    outcome = providers.get(provider).simulate(prompt, project, model, args.timeout)
    if outcome.status != "completed":
        raise harness.RunError(outcome.error if provider == "claude" else f"{outcome.error_kind}: {outcome.error}")
    return outcome.text, outcome.skills


def preflight(provider, model, args):
    """Check once that a client runs and can reach its model, before spending many runs."""
    project = harness.make_project(with_skills=False)
    try:
        ask("Reply with the word ok.", project, provider, model, args)
    finally:
        harness.remove_project(project)


def agent_prompt(intro, case):
    notes = harness.agent_notes(intro)
    called = case["invocation"]
    invocation = ""
    if called:
        args = f" with the arguments: {called['args']}" if called["args"] else " with no arguments"
        invocation = f"\nThe user invoked the {called['skill']} skill directly (as /{called['skill']}){args}.\n"
    return AGENT_PROMPT.format(notes=f"\n{notes}\n" if notes else "", invocation=invocation, prompt=case["prompt"])


def respond(intro, case, with_skills, args):
    project = harness.make_project(with_skills, providers.PROVIDERS[args.provider].skills_folder, args.skills)
    try:
        return ask(agent_prompt(intro, case), project, args.provider, args.model, args)
    finally:
        harness.remove_project(project)


def check_grades(graded, expected_count):
    if not isinstance(graded, list) or len(graded) != expected_count:
        raise TypeError(f"grader returned {graded!r:.200} for {expected_count} expectations")
    for item in graded:
        if not isinstance(item, dict) or not isinstance(item.get("passed"), bool):
            raise TypeError(f"grader item is not {{text, passed: true or false, evidence}}: {item!r:.200}")
    return graded


def grade(case, response, args):
    """Grade a response. Raises RunError, ValueError or TypeError when grading could not finish."""
    expectations = "\n".join(f"{n}. {text}" for n, text in enumerate(case["expectations"], start=1))
    prompt = GRADER_PROMPT.format(prompt=case["prompt"], response=response, expectations=expectations)
    project = harness.make_project(with_skills=False)
    try:
        text, _ = ask(prompt, project, args.grader_provider, args.grader_model, args)
    finally:
        harness.remove_project(project)
    graded = check_grades(harness.parse_json_reply(text).get("expectations"), len(case["expectations"]))
    passed = sum(item["passed"] for item in graded)
    return {
        "expectations": graded,
        "summary": {
            "passed": passed,
            "failed": len(graded) - passed,
            "total": len(graded),
            "pass_rate": passed / len(graded),
        },
    }


def errored(case, stage, error, trace=None):
    """A grading.json for a run that could not finish. Nothing in it was graded."""
    evidence = f"{stage} failed: {error}"
    return {
        "error": evidence,
        **({"traceback": trace} if trace else {}),
        "expectations": [{"text": text, "passed": False, "evidence": evidence} for text in case["expectations"]],
        "summary": {
            "passed": 0,
            "failed": len(case["expectations"]),
            "total": len(case["expectations"]),
            "pass_rate": 0.0,
        },
    }


def run_one(intro, case, config, args):
    folder = args.out / case["id"] / config
    if args.resume:
        saved = read_grading(folder)
        if saved and "error" not in saved:
            return case["id"], config, saved
    response, loaded = "", []
    try:
        try:
            response, loaded = respond(intro, case, config == "with_skill", args)
        except (harness.RunError, OSError) as error:
            grading = errored(case, "agent run", error)
        else:
            try:
                grading = grade(case, response, args)
            except (harness.RunError, OSError, ValueError, TypeError) as error:
                grading = errored(case, "grading", error)
        grading["skills_loaded"] = loaded
        save(folder, response, grading)
    # One broken case must not discard the results of every other case in the pool.
    except Exception as error:  # noqa: BLE001
        trace = traceback.format_exc()
        print(f"{case['id']} {config}:\n{trace}", file=sys.stderr, flush=True)
        grading = errored(case, "eval", f"{type(error).__name__}: {error}", trace)
        grading["skills_loaded"] = loaded
        try:
            save(folder, response, grading)
        except OSError as save_error:
            print(f"could not save {folder}: {save_error}", file=sys.stderr, flush=True)
    return case["id"], config, grading


def save(folder, response, grading):
    (folder / "outputs").mkdir(parents=True, exist_ok=True)
    (folder / "outputs" / "response.md").write_text(response + "\n", encoding="utf-8")
    (folder / "grading.json").write_text(json.dumps(grading, indent=2) + "\n", encoding="utf-8")


def cannot_resume(out, selection):
    """Why the results in `out` can't be continued with this selection, or None."""
    try:
        saved = json.loads((out / "selection.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"there is nothing to resume in {out}"
    calls = (saved.get("settings", {}).get("max_calls"), selection["settings"]["max_calls"])
    if None not in calls and calls[1] > calls[0]:
        saved = {**saved, "settings": {**saved["settings"], "max_calls": calls[1]}}  # This limit may go up.
    if saved == selection:
        return None
    changed = sorted(key for key in selection if saved.get(key) != selection[key])
    if changed == ["settings"]:
        changed = sorted(k for k, v in selection["settings"].items() if saved["settings"].get(k) != v)
    return f"{out} was made with a different {', '.join(changed)}. Start again with a new --out"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill", action="append", help="only cases for this skill (repeatable)")
    parser.add_argument("--case", action="append", help="only this case id, such as prune-4 (repeatable)")
    parser.add_argument("--cross-skill", action="store_true", help="only cases that belong to no single skill")
    parser.add_argument("--batch", type=batch_of, metavar="I/N", help="only the I-th of N even parts of the selection")
    parser.add_argument("--max-cases", type=int, help="refuse a selection larger than this")
    parser.add_argument("--max-calls", type=int, help="stop after this many model calls, resumes included")
    parser.add_argument("--resume", action="store_true", help="keep finished results in --out and run the rest")
    parser.add_argument("--check-batches", nargs="+", type=Path, metavar="DIR", help="check that results are complete")
    parser.add_argument("--dry-run", action="store_true", help="show what would run, without a model call")
    parser.add_argument(
        "--condition",
        default="worktree",
        help="skills to test: worktree (the default), current, rev:<commit> or variant:<name>",
    )
    clients = sorted(providers.PROVIDERS)
    parser.add_argument("--provider", choices=clients, default="claude", help="client for the agent under test")
    parser.add_argument("--model", help="model for the agent under test")
    parser.add_argument("--grader-provider", choices=clients, help="client for grading (default: --provider)")
    parser.add_argument("--grader-model", help="model for grading (default: --model, with the same client)")
    parser.add_argument("--no-baseline", action="store_true", help="skip the run without skills")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=600, help="seconds per agent run")
    parser.add_argument("--out", type=Path, default=Path("evals-out"), help="workspace for results")
    parser.add_argument("--list", action="store_true", help="list the selected cases and exit")
    parser.add_argument("--export", type=Path, help="write skill-creator evals.json per skill and exit")
    args = parser.parse_args(argv)
    if args.workers < 1 or args.timeout < 1:
        parser.error("--workers and --timeout must be at least 1")
    if any(limit is not None and limit < 1 for limit in (args.max_cases, args.max_calls)):
        parser.error("--max-cases and --max-calls must be at least 1")
    args.grader_provider = args.grader_provider or args.provider
    own_grader = args.grader_model or args.grader_provider != args.provider
    if args.grader_provider == args.provider:
        args.grader_model = args.grader_model or args.model

    whole = pairs = select_cases(args, parser)
    if args.check_batches:
        problems = check_batches(whole, args.check_batches)
        print("\n".join(problems) or f"Complete: {len(whole)} cases, each in exactly one batch with a result.")
        return 1 if problems else 0
    if args.batch:
        pairs = harness.take_batch(pairs, *args.batch)
    if args.export:
        by_skill = {}
        for _, case in pairs:
            # Cases that exercise no one skill, such as cross-skill workflow checks, go together.
            by_skill.setdefault(case["skill"] or "workflows", []).append(case)
        for skill, cases in by_skill.items():
            target = args.export / skill / "evals"
            target.mkdir(parents=True, exist_ok=True)
            data = harness.to_skill_creator_format(skill, cases)
            (target / "evals.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote evals.json for {len(by_skill)} groups to {args.export}")
        return 0
    if args.list:
        for _, case in pairs:
            print(f"{case['id']:<22} {case['skill'] or '-':<14} {case['prompt'][:80]}")
        print(f"{len(pairs)} case(s)")
        return 0
    if not pairs:
        parser.error("no cases match")
    if args.max_cases and len(pairs) > args.max_cases:
        parser.error(f"{len(pairs)} cases are over --max-cases {args.max_cases}. Use more batches")

    if args.condition == "plain":
        parser.error("the run without skills already is the plain condition")
    with tempfile.TemporaryDirectory(prefix="codepail-conditions-") as tmp:
        args.skills = harness.SKILLS
        if args.condition != "worktree":
            args.skills = Path(tmp) / "skills"
            try:
                conditions.build(args.condition, args.skills)
            except conditions.ConditionError as error:
                parser.error(str(error))
        missing = sorted({case["skill"] for _, case in pairs if case["skill"]} - conditions.names_in(args.skills))
        if missing:
            parser.error(f"{args.condition} has no skill named {', '.join(missing)}")
        return evaluate(whole, pairs, own_grader, args, parser)


def evaluate(whole, pairs, own_grader, args, parser):
    """Run and grade the chosen cases, unless this is a dry run."""
    configs = ["with_skill"] if args.no_baseline else ["with_skill", "without_skill"]
    selection = describe_selection(whole, pairs, args)
    print(f"Batch {selection['batch']} of selection {selection['selection']}: {len(pairs)} of {len(whole)} cases")
    if args.dry_run:
        calls = len(pairs) * len(configs) * 2 + 1 + bool(own_grader)
        limit = f", stopped after {args.max_calls}" if args.max_calls else ""
        print(
            f"Up to {calls} model calls{limit}, {args.workers} at a time, {args.timeout} s each. Nothing was started."
        )
        print("\n".join(case["id"] for _, case in pairs))
        return 0
    if args.resume:
        problem = cannot_resume(args.out, selection)
        if problem:
            parser.error(problem)

    args.calls = CallLimit(args.out / "calls.log", args.max_calls)
    if args.calls.path.exists() and not args.resume:
        args.calls.path.unlink()
    fresh = not args.out.exists()
    try:
        preflight(args.provider, args.model, args)
        if own_grader:
            preflight(args.grader_provider, args.grader_model, args)
    except (harness.RunError, OSError) as error:
        if fresh:
            shutil.rmtree(args.out, ignore_errors=True)  # It holds only the count of these calls.
        client = "Claude Code" if args.provider == args.grader_provider == "claude" else "The client"
        print(f"{client} could not run, so no cases were tried: {error}")
        return harness.EXIT_UNFINISHED
    if not args.resume:
        # What an earlier selection left here must not pass for this one's results after an interruption.
        (args.out / "benchmark.json").unlink(missing_ok=True)
        for _, case in pairs:
            for config in ("with_skill", "without_skill"):
                (args.out / case["id"] / config / "grading.json").unlink(missing_ok=True)
    (args.out / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")

    for number, (_, case) in enumerate(pairs, start=1):
        folder = args.out / case["id"]
        folder.mkdir(parents=True, exist_ok=True)
        metadata = {
            "eval_id": number,
            "eval_name": case["id"],
            "prompt": case["prompt"],
            "assertions": case["expectations"],
        }
        (folder / "eval_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    jobs = [(intro, case, config) for intro, case in pairs for config in configs]
    results = harness.run_pool(lambda job: run_one(*job, args), jobs, args.workers)

    totals = {config: {"cases": 0, "clean": 0, "errored": 0, "passed": 0, "total": 0} for config in configs}
    for case_id, config, grading in sorted(results, key=lambda r: (r[0], r[1])):
        summary, total = grading["summary"], totals[config]
        total["cases"] += 1
        if "error" in grading:
            # Errored runs stay out of the pass rates, so a broken baseline can't flatter the skills.
            total["errored"] += 1
            print(f"{case_id:<22} {config:<14} ERROR  {grading['error'].splitlines()[0][:150]}")
            continue
        total["clean"] += summary["failed"] == 0
        total["passed"] += summary["passed"]
        total["total"] += summary["total"]
        print(f"{case_id:<22} {config:<14} {summary['passed']}/{summary['total']}")
    print()
    for config, total in totals.items():
        rate = f"{total['passed'] / total['total']:.0%}" if total["total"] else "n/a"
        graded = total["cases"] - total["errored"]
        print(
            f"{config:<14} {total['clean']} of {graded} graded cases fully passed, {rate} of expectations, "
            f"{total['errored']} could not finish"
        )
    benchmark = {
        "provider": args.provider,
        "model": args.model,
        "grader_provider": args.grader_provider,
        "grader_model": args.grader_model,
        "totals": totals,
    }
    (args.out / "benchmark.json").write_text(json.dumps(benchmark, indent=2) + "\n", encoding="utf-8")
    if any(total["errored"] for total in totals.values()):
        return harness.EXIT_UNFINISHED
    with_skill = totals["with_skill"]
    return 0 if with_skill["clean"] == with_skill["cases"] else 1


if __name__ == "__main__":
    sys.exit(harness.main_guard(main))
