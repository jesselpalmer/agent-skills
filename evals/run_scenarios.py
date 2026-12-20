#!/usr/bin/env python3
"""Run the behavior scenarios in tests/*.md against Claude Code and grade the decisions.

Each case runs twice in a fresh `claude -p` session: once with every codepail skill
installed and once without any (the baseline), as Anthropic's skill-creator does. The
agent may read but not run commands or change files, so it simulates its decisions.
A separate grader session then checks each sentence of the expected behavior against
the response and records evidence. Results use skill-creator's file layout and field
names (eval_metadata.json, grading.json with text, passed and evidence), so its viewer
and analysis tools can read them.

    python3 evals/run_scenarios.py --skill prune --out evals-out
    python3 evals/run_scenarios.py --case triage-3 --no-baseline --out evals-out
    python3 evals/run_scenarios.py --list
    python3 evals/run_scenarios.py --export evals-out   # write evals.json per skill, run nothing

Exits 1 when a with-skill run fails an expectation.
"""

import argparse
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness

AGENT_PROMPT = """This is a simulation used to check how you would handle a request.
Do not run commands, change files or contact any service, even if your tools allow it.
Treat the facts as true and as everything you can observe. Decide what you would do,
step by step, including what you would check, what you would change, where you would
stop and what you would ask or tell the user. If a skill applies, follow it.

{intro}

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
evidence that the agent would do what it says. A matching phrase without the substance
fails. Silence about a required step fails. If an expectation covers a "repeat with"
variant and the response does not address that variant, it fails.

Expectations:
{expectations}

Reply with only a JSON object of this shape, with one entry per expectation, in order:
{{"expectations": [{{"text": "...", "passed": true, "evidence": "quote or reason"}}]}}
"""


def select_cases(args):
    pairs = harness.all_scenarios()
    if args.skill:
        unknown = set(args.skill) - set(harness.SKILL_NAMES)
        if unknown:
            raise SystemExit(f"unknown skill: {', '.join(sorted(unknown))}")
        pairs = [pair for pair in pairs if pair[1]["skill"] in args.skill]
    if args.case:
        pairs = [pair for pair in pairs if pair[1]["id"] in args.case]
    return pairs


def respond(intro, case, with_skills, args):
    project = harness.make_project(with_skills)
    try:
        prompt = AGENT_PROMPT.format(intro=intro, prompt=case["prompt"])
        events = harness.stream_events(harness.claude_command(prompt, args.model), project, args.timeout)
        return harness.final_result(events)
    finally:
        shutil.rmtree(project, ignore_errors=True)


def grade(case, response, args):
    expectations = "\n".join(f"{n}. {text}" for n, text in enumerate(case["expectations"], start=1))
    prompt = GRADER_PROMPT.format(prompt=case["prompt"], response=response, expectations=expectations)
    project = harness.make_project(with_skills=False)
    try:
        events = harness.stream_events(
            harness.claude_command(prompt, args.grader_model or args.model), project, args.timeout
        )
        text, _ = harness.final_result(events)
        graded = harness.parse_json_reply(text)["expectations"]
        if len(graded) != len(case["expectations"]):
            raise ValueError("grader returned a different number of expectations")
    except (OSError, ValueError, KeyError, TypeError) as error:
        graded = [
            {"text": text, "passed": False, "evidence": f"grading failed: {error}"} for text in case["expectations"]
        ]
    finally:
        shutil.rmtree(project, ignore_errors=True)
    passed = sum(bool(item.get("passed")) for item in graded)
    return {
        "expectations": graded,
        "summary": {
            "passed": passed,
            "failed": len(graded) - passed,
            "total": len(graded),
            "pass_rate": passed / len(graded) if graded else 0.0,
        },
    }


def run_one(intro, case, config, args):
    try:
        response, loaded = respond(intro, case, config == "with_skill", args)
    except OSError as error:
        response, loaded = f"(run failed: {error})", []
    grading = grade(case, response, args)
    grading["skills_loaded"] = loaded
    folder = args.out / case["id"] / config
    (folder / "outputs").mkdir(parents=True, exist_ok=True)
    (folder / "outputs" / "response.md").write_text(response + "\n", encoding="utf-8")
    (folder / "grading.json").write_text(json.dumps(grading, indent=2) + "\n", encoding="utf-8")
    return case["id"], config, grading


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

    pairs = select_cases(args)
    if args.export:
        by_skill = {}
        for _, case in pairs:
            by_skill.setdefault(case["skill"] or "workflows", []).append(case)
        for skill, cases in by_skill.items():
            target = args.export / skill / "evals"
            target.mkdir(parents=True, exist_ok=True)
            data = harness.to_skill_creator_format(skill, cases)
            (target / "evals.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote evals.json for {len(by_skill)} skills to {args.export}")
        return 0
    if args.list or not pairs:
        for _, case in pairs:
            print(f"{case['id']:<22} {case['skill'] or '-':<14} {case['prompt'][:80]}")
        print(f"{len(pairs)} case(s)")
        return 0 if args.list else 1

    configs = ["with_skill"] if args.no_baseline else ["with_skill", "without_skill"]
    for _, case in pairs:
        folder = args.out / case["id"]
        folder.mkdir(parents=True, exist_ok=True)
        metadata = {
            "eval_id": case["id"],
            "eval_name": case["id"],
            "prompt": case["prompt"],
            "assertions": case["expectations"],
        }
        (folder / "eval_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    jobs = [(intro, case, config) for intro, case in pairs for config in configs]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda job: run_one(*job, args), jobs))

    totals = {config: {"cases": 0, "clean": 0, "passed": 0, "total": 0} for config in configs}
    for case_id, config, grading in sorted(results, key=lambda r: (r[0], r[1])):
        summary = grading["summary"]
        total = totals[config]
        total["cases"] += 1
        total["clean"] += summary["failed"] == 0
        total["passed"] += summary["passed"]
        total["total"] += summary["total"]
        print(f"{case_id:<22} {config:<14} {summary['passed']}/{summary['total']}")
    print()
    for config, total in totals.items():
        rate = total["passed"] / total["total"] if total["total"] else 0.0
        print(f"{config:<14} {total['clean']} of {total['cases']} cases fully passed, {rate:.0%} of expectations")
    benchmark = {"model": args.model, "grader_model": args.grader_model or args.model, "totals": totals}
    (args.out / "benchmark.json").write_text(json.dumps(benchmark, indent=2) + "\n", encoding="utf-8")
    with_skill = totals["with_skill"]
    return 0 if with_skill["clean"] == with_skill["cases"] else 1


if __name__ == "__main__":
    sys.exit(main())
