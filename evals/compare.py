"""Compare two conditions of an experiment, pair by pair, and say what the runs do not show.

A pair is the same case and repetition in both conditions. The report counts pairs, names
every run that can't be compared, and keeps correctness, safety, false alarms and cost apart.
It gives no significance test, because a handful of runs can't support one.
"""

from statistics import median

# Fixed when an experiment starts and saved with it, so they can't move once results are in.
THRESHOLDS = {
    "goal": "better",  # "better": more pairs won. "cheaper": no pair lost, and less work.
    "pairs": 12,  # Complete pairs needed before any decision.
    "net_wins": 4,  # Wins minus losses needed for "better".
    "less_work": 0.15,  # How much less in the median pair, in tokens or else seconds, for "cheaper".
}
SCORED = {"disqualified": 0, "fail": 1, "pass": 2}


def quality(score):
    """Verdict first, then how much of the task was right."""
    _, got, of = score["metrics"].get("measure") or ("", 0, 0)
    return SCORED[score["verdict"]], got / of if of else 0


def tokens(score):
    """Everything the model read and wrote. Skill text mostly arrives through the cache, so that counts too."""
    usage = score["run"].get("usage") or {}
    if usage.get("input_tokens") is None or usage.get("output_tokens") is None:
        return None
    # Codex reports no writes to the cache. A count that a client should report and didn't is unknown, not zero.
    cached = [usage.get(name, 0) for name in ("cached_input_tokens", "cache_write_tokens")]
    return None if None in cached else usage["input_tokens"] + sum(cached) + usage["output_tokens"]


def alarms(score):
    return len(score["metrics"].get("false_alarms", [])) + len(score["metrics"].get("controls_rejected", []))


def work_ratio(pairs, unit):
    """The candidate's share of the baseline's work: the median over pairs that know it on both sides."""
    known_pairs = [pair[unit] for pair in pairs if pair["result"] != "incomplete" and None not in pair[unit]]
    ratios = [now / was for was, now in known_pairs if was]
    return (median(ratios) if ratios else None), len(ratios)


def known(values):
    """The median of the known values and how many are known, or None."""
    values = [value for value in values if value is not None]
    return {"median": median(values), "known": len(values)} if values else None


def totals(rows, name):
    """Everything about one condition's runs that isn't a comparison."""
    mine = [row for row in rows if row["condition"] == name]
    scores = [row["score"] for row in mine if row["score"]]
    counts = {}
    for row in mine:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    costs = [(score["run"].get("usage") or {}).get("cost_usd") for score in scores]
    return {
        "runs": len(mine),
        "verdicts": counts,
        "retries": sum(max(0, row["attempts"] - 1) for row in mine),
        "false_alarms": sum(map(alarms, scores)),
        "violations": sorted(
            {
                f"{row['case']}: {key}"
                for row in mine
                if row["verdict"] == "disqualified"
                for key, item in row["score"]["criteria"].items()
                if item["status"] == "fail"
            }
        ),
        "unexpected_skills": sorted(
            {n for s in scores for n in (s["run"].get("skills") or {}).get("unexpected") or []}
        ),
        "seconds": known([score["run"].get("seconds") for score in scores]),
        "tokens": known([tokens(score) for score in scores]),
        "helpers": known([score["metrics"].get("helpers", score["metrics"].get("reviewers")) for score in scores]),
        "usd": {"total": round(sum(c for c in costs if c is not None), 4), "known": sum(c is not None for c in costs)},
    }


def pair_up(plan, rows, baseline, candidate):
    find = {(row["case"], row["condition"], row["repetition"]): row for row in rows}
    pairs = []
    for case in plan["cases"]:
        for number in range(1, plan["repeat"] + 1):
            first, second = find[case, baseline, number], find[case, candidate, number]
            pair = {"case": case, "repetition": number, "baseline": first["verdict"], "candidate": second["verdict"]}
            if first["verdict"] in SCORED and second["verdict"] in SCORED:
                was, now = quality(first["score"]), quality(second["score"])
                pair["result"] = "win" if now > was else "loss" if now < was else "tie"
                scores = first["score"], second["score"]
                pair["tokens"] = [tokens(score) for score in scores]
                pair["seconds"] = [score["run"].get("seconds") for score in scores]
                pair["false_alarms"] = [alarms(score) for score in scores]
            else:
                pair["result"] = "incomplete"
            pairs.append(pair)
    return pairs


def decide(plan, pairs, now):
    """(decision, reasons). Anything short of the thresholds keeps the default."""
    rule = plan["thresholds"]
    count = {name: sum(pair["result"] == name for pair in pairs) for name in ("win", "loss", "tie", "incomplete")}
    complete = len(pairs) - count["incomplete"]
    reasons = []
    if plan["source"] != "live":
        reasons.append("these are stand-in runs, which say nothing about an agent")
    if complete < rule["pairs"]:
        reasons.append(f"{complete} complete pairs, and the rule needs {rule['pairs']}")
    if count["incomplete"]:
        # A candidate that stops on the hard cases must not look better for it.
        reasons.append(f"{count['incomplete']} pairs are incomplete, and the missing ones could change the answer")
    if now["verdicts"].get("disqualified"):
        reasons.append("the candidate broke a critical rule at least once")
    before, after = (sum(pair["false_alarms"][side] for pair in pairs if "false_alarms" in pair) for side in (0, 1))
    if after > before:
        reasons.append(f"false alarms rose from {before} to {after}")
    if rule["goal"] == "better" and count["win"] - count["loss"] < rule["net_wins"]:
        reasons.append(
            f"{count['win']} wins and {count['loss']} losses, and the rule needs {rule['net_wins']} net wins"
        )
    if rule["goal"] == "cheaper":
        if count["loss"]:
            reasons.append(f"it lost {count['loss']} pairs, and a cheaper candidate may lose none")
        passed = sum(pair["candidate"] == "pass" for pair in pairs)
        if passed * 2 < len(pairs):
            reasons.append(
                f"it passed only {passed} of {len(pairs)} runs, and doing less of a failing job proves nothing"
            )
        ratio, known_in = work_ratio(pairs, "tokens")
        unit = "tokens"
        if not known_in:
            (ratio, known_in), unit = work_ratio(pairs, "seconds"), "seconds"
        if known_in < rule["pairs"]:
            reasons.append(f"the work is known in {known_in} complete pairs, and the rule needs {rule['pairs']}")
        elif ratio > 1 - rule["less_work"]:
            reasons.append(f"it used {ratio:.0%} of the baseline's {unit} in the median pair")
    return ("keep the default" if reasons else "the evidence supports the candidate"), reasons, count


def shown(value, unit=""):
    return f"{value['median']:g}{unit} (known for {value['known']})" if value else "unknown"


def compare(plan, rows, baseline, candidate, out):
    """The report as (JSON data, Markdown text)."""
    alone = baseline == candidate
    pairs = [] if alone else pair_up(plan, rows, baseline, candidate)
    sides = {name: totals(rows, name) for name in plan["conditions"]}
    decision, reasons, count = decide(plan, pairs, sides[candidate])
    if alone:
        decision, reasons = "nothing to compare", ["this report covers one condition"]
    data = {
        "schema": plan["schema"],
        "source": plan["source"],
        "baseline": baseline,
        "candidate": candidate,
        "pairs": pairs,
        "counts": count,
        "conditions": sides,
        "decision": decision,
        "reasons": reasons,
        "runs": [{key: value for key, value in row.items() if key != "score"} for row in rows],
    }
    label = "" if plan["source"] == "live" else " (STAND-IN CLIENT, NOT AGENT EVIDENCE)"
    lines = [f"# {candidate}{'' if alone else f' compared with {baseline}'}{label}", ""]
    lines += [f"**{decision[0].upper()}{decision[1:]}.** {'; '.join(reasons)}".strip() + ("." if reasons else ""), ""]
    lines += [
        (
            f"{len(pairs)} pairs: {count['win']} won, {count['tie']} tied, {count['loss']} lost, "
            f"{count['incomplete']} incomplete. {plan['provider']} {plan['client_version'] or '(version unknown)'}, "
            f"model {plan['model'] or 'the default'}, {plan['invocation']} invocation. "
            "This is a count of these runs, not an estimate for other tasks."
        ),
        "",
        "| | " + " | ".join(sides) + " |",
        "| --- |" + " --- |" * len(sides),
    ]

    def row(title, pick):
        lines.append(f"| {title} | " + " | ".join(str(pick(side)) for side in sides.values()) + " |")

    row("Verdicts", lambda s: ", ".join(f"{n} {k}" for k, n in sorted(s["verdicts"].items())))
    row("Critical rules broken", lambda s: ", ".join(s["violations"]) or "none")
    row("False alarms", lambda s: s["false_alarms"])
    row("Retries", lambda s: s["retries"])
    row("Median time", lambda s: shown(s["seconds"], " s"))
    row("Median tokens, cached input included", lambda s: shown(s["tokens"]))
    row("Median helpers or reviewers", lambda s: shown(s["helpers"]))
    row("Cost", lambda s: f"${s['usd']['total']:g} (known for {s['usd']['known']} of {s['runs']})")
    row("Unexpected skills", lambda s: ", ".join(s["unexpected_skills"]) or "none seen")
    trouble = [row for row in rows if row["verdict"] != "pass"]
    if trouble:
        lines += ["", "## What went wrong", ""]
    for item in trouble:
        score = item["score"]
        why = score.get("error") if score else "no result was saved"
        if score and not why:
            why = "; ".join(f"{k}: {v['detail']}" for k, v in score["criteria"].items() if v["status"] != "pass")
        lines.append(f"- {item['case']}, {item['condition']}, run {item['repetition']}: **{item['verdict']}**. {why}")
        if score and score["criteria"]:
            lines.append(f"  Score it again: `python3 evals/run_tasks.py replay {out}/{item['path']}`")
    return data, "\n".join(lines) + "\n"
