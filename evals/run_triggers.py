#!/usr/bin/env python3
"""Check that each skill's description makes Claude Code pick the right skill.

Every codepail skill is installed into a temporary project, so the skills compete with
each other the way they do for a real user. Each query in triggers.json runs in a fresh
`claude -p` session, several times, and the first skill the agent loads is recorded.
A query passes when the expected skill, or one listed in `also`, is picked in at least
half its runs. For a query whose skill is null, the right pick is no skill. A query with
any run that could not finish is reported as an error, not scored.

    python3 evals/run_triggers.py                 # every query, 3 runs each
    python3 evals/run_triggers.py --skill prune   # queries that involve prune
    python3 evals/run_triggers.py --model claude-haiku-5-5 --runs 1
    python3 evals/run_triggers.py --queries my-queries.json   # your own, in the same format
    python3 evals/run_triggers.py --export out/   # write skill-creator eval sets, run nothing

Exits 1 when a query fails, and 3 when runs could not finish (a bad API key or model,
a rate limit, a timeout), because those results say nothing about the descriptions.
Bad arguments exit 2.
"""

import argparse
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness
import providers


def per_skill_sets(queries):
    """skill-creator's trigger eval format: one list of {query, should_trigger} per skill."""
    sets = {}
    for name in harness.SKILL_NAMES:
        sets[name] = [
            {"query": item["query"], "should_trigger": item["skill"] == name}
            for item in queries
            # A query where this skill is a fair alternative tests neither way.
            if name not in item.get("also", [])
        ]
    return sets


def run_query(query, model, timeout):
    """The skill a run picks first, None for no skill, or {"error": reason} for a failed run."""
    project = None
    try:
        project = harness.make_project()
        return providers.get("claude").first_pick(query, project, model, timeout)
    except (harness.RunError, OSError) as error:
        return {"error": str(error)}
    # One broken run must not discard the results of every other run in the pool.
    except Exception as error:  # noqa: BLE001
        traceback.print_exc()
        return {"error": f"{type(error).__name__}: {error}"}
    finally:
        if project:
            harness.remove_project(project)


def preflight(model, timeout=120):
    """Check once that Claude Code runs and can reach the model, before spending many runs."""
    project = harness.make_project(with_skills=False)
    try:
        outcome = providers.get("claude").simulate("Reply with the word ok.", project, model, timeout)
        if outcome.status != "completed":
            raise harness.RunError(outcome.error)
    finally:
        harness.remove_project(project)


def summarize(queries, picks, threshold):
    """Score each query on its finished runs. A query with any run that could not finish is an ERROR."""
    rows = []
    for item, chosen in zip(queries, picks):
        accepted = {item["skill"], *item.get("also", [])}
        finished = [pick for pick in chosen if not isinstance(pick, dict)]
        errors = [pick["error"] for pick in chosen if isinstance(pick, dict)]
        rate = sum(pick in accepted for pick in finished) / len(finished) if finished else None
        status = "ERROR" if errors else "PASS" if rate >= threshold else "FAIL"
        rows.append({**item, "picks": finished, "errors": errors, "rate": rate, "status": status})
    return rows


def routing(rows):
    """What the picks add up to, counted in runs. A run that could not finish is unknown, never "no skill"."""
    counts = dict.fromkeys(("asked", "expected", "alternative", "other", "none", "unknown"), 0)
    controls = {"asked": 0, "none": 0, "needless": 0, "unknown": 0}
    for row in rows:
        side = counts if row["skill"] else controls
        side["asked"] += len(row["picks"]) + len(row["errors"])
        side["unknown"] += len(row["errors"])
        for pick in row["picks"]:
            if not row["skill"]:
                # A control can name a skill that is a fair answer too.
                controls["needless" if pick and pick not in row.get("also", []) else "none"] += 1
            elif pick == row["skill"]:
                counts["expected"] += 1
            elif pick in row.get("also", []):
                counts["alternative"] += 1
            else:
                counts["other" if pick else "none"] += 1
    return {"skills": counts, "controls": controls}


def describe(found):
    """The counts in two lines. The first tool call decides, so a skill loaded later still counts as none here."""
    skills, controls = found["skills"], found["controls"]
    return (
        f"Requests for a skill, {skills['asked']} runs: {skills['expected']} picked it first, "
        f"{skills['alternative']} an accepted alternative, {skills['other']} another skill, "
        f"{skills['none']} none (missed opportunities), {skills['unknown']} unknown.\n"
        f"Requests for no skill, {controls['asked']} runs: {controls['none']} loaded none or an accepted one first, "
        f"{controls['needless']} loaded one needlessly, {controls['unknown']} unknown."
    )


def queries_file(text):
    """The queries of a file, checked, so that a typo in it can't pass for a missed skill."""
    try:
        queries = harness.load_triggers(Path(text))
        for item in queries:
            named = [item["skill"], *item.get("also", [])]
            if (
                set(item) - {"query", "skill", "also"}
                or not isinstance(item["query"], str)
                or not item["query"].strip()
            ):
                raise ValueError(f"{item!r} may hold only a query, a skill and also")
            if set(named) - {*harness.SKILL_NAMES, None}:
                raise ValueError(f"{item['query'][:60]!r} names an unknown skill")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise argparse.ArgumentTypeError(f"{text} has no usable queries: {error}") from None
    return queries


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill", action="append", help="only queries that expect or may pick this skill")
    parser.add_argument(
        "--queries", type=queries_file, metavar="PATH", help="use these queries instead of triggers.json"
    )
    parser.add_argument("--provider", choices=sorted(providers.PROVIDERS), default="claude")
    parser.add_argument("--model", help="model for claude -p, such as claude-haiku-5-5")
    parser.add_argument("--runs", type=int, default=3, help="runs per query (default 3)")
    parser.add_argument("--threshold", type=float, default=0.5, help="share of runs that must pick right")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=120, help="seconds per run")
    parser.add_argument("--out", type=Path, help="write results.json here")
    parser.add_argument("--export", type=Path, help="write per-skill eval sets to this folder and exit")
    args = parser.parse_args(argv)
    if args.runs < 1 or args.workers < 1 or args.timeout < 1:
        parser.error("--runs, --workers and --timeout must be at least 1")
    unsupported = providers.trigger_support(args.provider)
    if unsupported:
        parser.error(unsupported)

    queries = harness.load_triggers() if args.queries is None else args.queries
    if args.export:
        args.export.mkdir(parents=True, exist_ok=True)
        for name, items in per_skill_sets(queries).items():
            (args.export / f"{name}.json").write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {len(harness.SKILL_NAMES)} eval sets to {args.export}")
        return 0
    if args.skill:
        unknown = set(args.skill) - set(harness.SKILL_NAMES)
        if unknown:
            parser.error(f"unknown skill: {', '.join(sorted(unknown))}")
        queries = [q for q in queries if {q["skill"], *q.get("also", [])} & set(args.skill)]
    if not queries:
        parser.error("no trigger queries match")

    try:
        preflight(args.model, args.timeout)
    except (harness.RunError, OSError) as error:
        print(f"Claude Code could not run, so no queries were tried: {error}")
        return harness.EXIT_UNFINISHED

    jobs = [(i, q["query"]) for i, q in enumerate(queries) for _ in range(args.runs)]
    picks = [[] for _ in queries]
    results = harness.run_pool(lambda job: (job[0], run_query(job[1], args.model, args.timeout)), jobs, args.workers)
    for index, chosen in results:
        picks[index].append(chosen)

    rows = summarize(queries, picks, args.threshold)
    for row in rows:
        expected = row["skill"] or "none"
        chosen = ", ".join(str(pick or "none") for pick in row["picks"]) or "-"
        print(f"{row['status']:<5}  expected {expected:<14} got {chosen:<40} {row['query'][:70]}")
        for error in row["errors"]:
            print(f"       run failed: {error}")
    counts = {status: sum(row["status"] == status for row in rows) for status in ("PASS", "FAIL", "ERROR")}
    failed_runs = sum(len(row["errors"]) for row in rows)
    print(f"\n{counts['PASS']} of {len(rows)} queries passed with {args.runs} run(s) each.", end=" ")
    print(f"{counts['FAIL']} failed. {failed_runs} run(s) could not finish.")
    found = routing(rows)
    print(describe(found))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps({"model": args.model, "routing": found, "results": rows}, indent=2) + "\n", encoding="utf-8"
        )
    if failed_runs:
        return harness.EXIT_UNFINISHED
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(harness.main_guard(main))
