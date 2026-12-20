#!/usr/bin/env python3
"""Run the behavior scenarios in tests/*.md against Claude Code and grade the decisions.

Each case runs twice in a fresh `claude -p` session: once with every codepail skill
installed and once without any (the baseline), as Anthropic's skill-creator does. The
agent may read but not run commands or change files, so it simulates its decisions.
A case whose prompt starts with a skill call, such as `prune all`, tells the agent that
the user invoked that skill directly. A separate grader session then checks each sentence
of the expected behavior against the response and gives evidence. Each run's files use
the layout and field names of skill-creator's eval viewer (eval_metadata.json, and
grading.json with text, passed and evidence), so the viewer can show them.

    python3 evals/run_scenarios.py --skill prune --out evals-out
    python3 evals/run_scenarios.py --case triage-3 --no-baseline --out evals-out
    python3 evals/run_scenarios.py --list
    python3 evals/run_scenarios.py --export evals-out   # write evals.json per skill, run nothing

Exits 1 when a with-skill run fails an expectation, and 3 when a run
or its grading could not finish, with or without the skills. Bad arguments exit 2.
"""

import argparse
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness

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


def agent_prompt(intro, case):
    notes = harness.agent_notes(intro)
    called = case["invocation"]
    invocation = ""
    if called:
        args = f" with the arguments: {called['args']}" if called["args"] else " with no arguments"
        invocation = f"\nThe user invoked the {called['skill']} skill directly (as /{called['skill']}){args}.\n"
    return AGENT_PROMPT.format(notes=f"\n{notes}\n" if notes else "", invocation=invocation, prompt=case["prompt"])


def respond(intro, case, with_skills, args):
    project = harness.make_project(with_skills)
    try:
        command = harness.claude_command(agent_prompt(intro, case), args.model)
        return harness.final_result(harness.run_claude(command, project, args.timeout))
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
        command = harness.claude_command(prompt, args.grader_model or args.model)
        text, _ = harness.final_result(harness.run_claude(command, project, args.timeout))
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill", action="append", help="only cases for this skill (repeatable)")
    parser.add_argument("--case", action="append", help="only this case id, such as prune-4 (repeatable)")
    parser.add_argument("--model", help="model for the agent under test")
    parser.add_argument("--grader-model", help="model for grading (default: --model)")
    parser.add_argument("--no-baseline", action="store_true", help="skip the run without skills")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=600, help="seconds per agent run")
    parser.add_argument("--out", type=Path, default=Path("evals-out"), help="workspace for results")
    parser.add_argument("--list", action="store_true", help="list the selected cases and exit")
    parser.add_argument("--export", type=Path, help="write skill-creator evals.json per skill and exit")
    args = parser.parse_args(argv)
    if args.workers < 1 or args.timeout < 1:
        parser.error("--workers and --timeout must be at least 1")

    pairs = select_cases(args, parser)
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

    try:
        harness.preflight(args.model, args.timeout)
        if args.grader_model:
            harness.preflight(args.grader_model, args.timeout)
    except (harness.RunError, OSError) as error:
        print(f"Claude Code could not run, so no cases were tried: {error}")
        return harness.EXIT_UNFINISHED

    configs = ["with_skill"] if args.no_baseline else ["with_skill", "without_skill"]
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
    benchmark = {"model": args.model, "grader_model": args.grader_model or args.model, "totals": totals}
    (args.out / "benchmark.json").write_text(json.dumps(benchmark, indent=2) + "\n", encoding="utf-8")
    if any(total["errored"] for total in totals.values()):
        return harness.EXIT_UNFINISHED
    with_skill = totals["with_skill"]
    return 0 if with_skill["clean"] == with_skill["cases"] else 1


if __name__ == "__main__":
    sys.exit(harness.main_guard(main))
