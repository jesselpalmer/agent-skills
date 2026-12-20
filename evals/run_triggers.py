#!/usr/bin/env python3
"""Check that each skill's description makes Claude Code pick the right skill.

Every codepail skill is installed into a temporary project, so the skills compete with
each other the way they do for a real user. Each query in triggers.json runs in a fresh
`claude -p` session, several times, and the first skill the agent loads is recorded.
A query passes when the expected skill (or no skill, for null) wins at least half the runs.

    python3 evals/run_triggers.py                 # every query, 3 runs each
    python3 evals/run_triggers.py --skill prune   # queries that involve prune
    python3 evals/run_triggers.py --model claude-haiku-5-5 --runs 1
    python3 evals/run_triggers.py --export out/   # write skill-creator eval sets, run nothing

Exits 1 when any query fails, so a workflow can gate on it.
"""

import argparse
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness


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
    project = harness.make_project()
    try:
        events = harness.stream_events(harness.claude_command(query, model), project, timeout)
        return harness.first_skill(events)
    except OSError as error:  # A run that cannot start counts as a miss, not a crash of the whole eval.
        return f"error: {error}"
    finally:
        shutil.rmtree(project, ignore_errors=True)


def summarize(queries, picks, threshold):
    rows, failed = [], 0
    for item, chosen in zip(queries, picks):
        accepted = {item["skill"], *item.get("also", [])}
        hits = sum(pick in accepted for pick in chosen)
        passed = hits / len(chosen) >= threshold
        failed += not passed
        rows.append({**item, "picks": chosen, "rate": hits / len(chosen), "passed": passed})
    return rows, failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill", action="append", help="only queries that expect or may pick this skill")
    parser.add_argument("--model", help="model for claude -p, such as claude-haiku-5-5")
    parser.add_argument("--runs", type=int, default=3, help="runs per query (default 3)")
    parser.add_argument("--threshold", type=float, default=0.5, help="share of runs that must pick right")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=120, help="seconds per run")
    parser.add_argument("--out", type=Path, help="write results.json here")
    parser.add_argument("--export", type=Path, help="write per-skill eval sets to this folder and exit")
    args = parser.parse_args(argv)

    queries = harness.load_triggers()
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

    jobs = [(i, q["query"]) for i, q in enumerate(queries) for _ in range(args.runs)]
    picks = [[] for _ in queries]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = pool.map(lambda job: (job[0], run_query(job[1], args.model, args.timeout)), jobs)
        for index, chosen in results:
            picks[index].append(chosen)

    rows, failed = summarize(queries, picks, args.threshold)
    for row in rows:
        mark = "PASS" if row["passed"] else "FAIL"
        expected = row["skill"] or "none"
        chosen = ", ".join(str(pick or "none") for pick in row["picks"])
        print(f"{mark}  expected {expected:<14} got {chosen:<40} {row['query'][:70]}")
    print(f"\n{len(rows) - failed} of {len(rows)} queries passed with {args.runs} run(s) each.")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"model": args.model, "results": rows}, indent=2) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
