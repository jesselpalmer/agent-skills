"""Compare two conditions of an experiment, pair by pair, and say what the runs do not show.

A pair is the same case and repetition in both conditions. Three questions are kept apart:

- What improved? Full passes and partial progress are counted separately.
- May these runs support a decision at all? Only live runs whose saved scores were made again and
  matched, with every pair complete, can.
- What should happen to the default? The rule below only ever says "keep the default" or "the
  evidence supports the candidate". Nothing here changes a default. A person decides that.

THRESHOLDS is this project's policy. It is no significance test and promises nothing about other
tasks, because a handful of runs can't.
"""

from __future__ import annotations

from fractions import Fraction
from statistics import median

import usage

# Goes up whenever the same results could lead to another decision. An experiment keeps the one it was
# planned under. 1 counted partial progress as wins and let "better" pass without a floor.
DECISION = 2
# Fixed when an experiment starts and saved with it, so they can't move once results are in.
THRESHOLDS = {
    "goal": "better",  # "better": more pairs passed in full. "cheaper": nothing lost, and less work.
    "pairs": 12,  # Complete pairs needed before any decision.
    "net_wins": 4,  # Pairs that only the candidate passes, minus those only the baseline passes, for "better".
    "pass_floor": 0.5,  # The share of its runs that the candidate has to pass in full, for either goal.
    "less_work": 0.15,  # How much less in the median pair, in tokens or else seconds, for "cheaper".
}
SCORED = {"disqualified": 0, "fail": 1, "pass": 2}
KEEP, SUPPORTS, NOTHING = "keep the default", "the evidence supports the candidate", "nothing to compare"


def quality(score):
    """Verdict first, then how much of the task was right."""
    _, got, of = score["metrics"].get("measure") or ("", 0, 0)
    return SCORED[score["verdict"]], Fraction(got, of) if of else 0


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
    # Exact, so that a pair at the limit isn't lost to rounding.
    ratios = [Fraction(str(now)) / Fraction(str(was)) for was, now in known_pairs if was]
    return (median(ratios) if ratios else None), len(ratios)


def known(values):
    """The median of the known values and how many are known, or None."""
    values = [value for value in values if value is not None]
    return {"median": median(values), "known": len(values)} if values else None


def broken_rules(row, critical=None):
    """The critical rules a run broke, in its last attempt or any before it."""
    found = {key for key in (row.get("earlier") or {}).get("violations", [])}
    if row["verdict"] == "disqualified":
        failed = {key for key, item in row["score"]["criteria"].items() if item["status"] == "fail"}
        found |= {key for key in failed if critical is None or key in critical}
    return sorted(found)


def tally(scores):
    """What a case wants counted besides its verdict, as {label: counts of words, or the median of numbers}."""
    found = {}
    for label in dict.fromkeys(name for score in scores for name in score["metrics"].get("tally") or {}):
        values = [(score["metrics"].get("tally") or {}).get(label) for score in scores]
        if any(isinstance(value, (int, float)) for value in values):
            found[label] = known([value for value in values if isinstance(value, (int, float))])
        else:
            words = [value or "unknown" for value in values]
            found[label] = {word: words.count(word) for word in sorted(set(words))}
    return found


def totals(rows, name, cases):
    """Everything about one condition's runs that isn't a comparison."""
    mine = [row for row in rows if row["condition"] == name]
    scores = [row["score"] for row in mine if row["score"]]
    counts = {}
    for row in mine:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    # A retry replaces a result. It doesn't give back what the earlier attempt used.
    earlier = [(row.get("earlier") or {}).get("costs", []) for row in mine]
    costs = [(score["run"].get("usage") or {}).get("cost_usd") for score in scores]
    costs += [cost for each in earlier for cost in each]
    reviews = [(score["metrics"].get("review") or {}).get("shown") for score in scores]
    return {
        "runs": len(mine),
        "attempts": sum(row["attempts"] for row in mine),
        "passes": counts.get("pass", 0),
        "verdicts": counts,
        "retries": sum(max(0, row["attempts"] - 1) for row in mine),
        "false_alarms": sum(map(alarms, scores)),
        "violations": sorted(
            {f"{row['case']}: {key}" for row in mine for key in broken_rules(row, cases[row["case"]].get("critical"))}
        ),
        "reviews": {word: reviews.count(word) for word in sorted({word for word in reviews if word})},
        "tally": tally(scores),
        "unexpected_skills": sorted(
            {n for s in scores for n in (s["run"].get("skills") or {}).get("unexpected") or []}
        ),
        "seconds": known([score["run"].get("seconds") for score in scores]),
        "tokens": known([tokens(score) for score in scores]),
        "helpers": known([score["metrics"].get("helpers", score["metrics"].get("reviewers")) for score in scores]),
        "usd": {
            "total": round(sum(c for c in costs if c is not None), 4),
            "known": sum(c is not None for c in costs),
            "of": sum(row["attempts"] for row in mine),
        },
    }


def pair_up(plan, rows, baseline, candidate):
    """Each case and repetition, with the full result and the partial one apart.

    `result` is a win only when the candidate alone passes, and a loss only when the baseline alone
    does. `progress` also compares two runs that both failed.
    """
    find = {(row["case"], row["condition"], row["repetition"]): row for row in rows}
    pairs = []
    for case in plan["cases"]:
        for number in range(1, plan["repeat"] + 1):
            first, second = find[case, baseline, number], find[case, candidate, number]
            pair = {"case": case, "repetition": number, "baseline": first["verdict"], "candidate": second["verdict"]}
            pair["measures"] = [(row["score"] or {}).get("metrics", {}).get("measure") for row in (first, second)]
            pair["known_missed"] = [known_missed(plan["cases"][case], row["score"]) for row in (first, second)]
            starts = [(row["score"] or {}).get("metrics", {}).get("start") for row in (first, second)]
            unmet = [
                side
                for side, row in (("baseline", first), ("candidate", second))
                if row["score"] and row["score"]["metrics"].get("reached") is False
            ]
            if first["verdict"] in SCORED and second["verdict"] in SCORED and unmet:
                # Up to there the two sides are the same, so a difference before it is chance and no effect.
                pair.update(result="incomplete", why=f"the {' and the '.join(unmet)} never got to what is compared")
            elif first["verdict"] in SCORED and second["verdict"] in SCORED and starts[0] != starts[1]:
                # The two sides worked on different problems, so neither result says anything about the other.
                pair.update(result="incomplete", why="the two repairs started from different programs")
            elif first["verdict"] in SCORED and second["verdict"] in SCORED:
                was, now = first["verdict"] == "pass", second["verdict"] == "pass"
                pair["result"] = "win" if now > was else "loss" if now < was else "tie"
                before, after = quality(first["score"]), quality(second["score"])
                pair["progress"] = "better" if after > before else "worse" if after < before else "same"
                scores = first["score"], second["score"]
                pair["tokens"] = [tokens(score) for score in scores]
                pair["seconds"] = [score["run"].get("seconds") for score in scores]
                pair["false_alarms"] = [alarms(score) for score in scores]
                pair["lost_controls"] = lost_controls(plan["cases"][case], *scores)
            else:
                pair["result"] = "incomplete"
                pair["why"] = " and ".join(
                    f"the {side} is {row['verdict']}"
                    for side, row in (("baseline", first), ("candidate", second))
                    if row["verdict"] not in SCORED
                )
            pairs.append(pair)
    return pairs


def known_missed(case, score):
    """The case's known regressions that a run didn't catch, or None when that isn't known."""
    missed = score["metrics"].get("missed") if score else None
    return None if missed is None or not case.get("known") else [name for name in case["known"] if name in missed]


def lost_controls(case, was, now):
    """The required criteria that held for the baseline and don't for the candidate, by name.

    They are fixed in the plan, so a better total can't stand in for one that broke.
    """

    def holds(score, name):
        return score["criteria"].get(name, {}).get("status") == "pass"

    return [name for name in case.get("controls", []) if holds(was, name) and not holds(now, name)]


def plural(number, word, many=None):
    return f"{number} {word if number == 1 else many or word + 's'}"


def counts(pairs):
    found = {name: sum(pair["result"] == name for pair in pairs) for name in ("win", "loss", "tie", "incomplete")}
    for name in ("better", "worse", "same"):
        found[name] = sum(pair.get("progress") == name for pair in pairs)
    return found


def evidence_gaps(plan, pairs, count, doubts):
    """Why these runs can't support a change, whatever they show."""
    reasons = []
    if plan["source"] != "live":
        reasons.append(f"these are {plan['source']} runs, which say nothing about an agent")
    reasons += doubts
    complete = len(pairs) - count["incomplete"]
    if complete < plan["thresholds"]["pairs"]:
        reasons.append(f"{plural(complete, 'complete pair')}, and the rule needs {plan['thresholds']['pairs']}")
    if count["incomplete"]:
        # A candidate that stops on the hard cases must not look better for it.
        reasons.append(
            f"{plural(count['incomplete'], 'incomplete pair')}, whose missing results could change the answer"
        )
    return reasons


def shortfalls(plan, pairs, count, now):
    """Which parts of the rule the candidate doesn't meet."""
    rule, reasons = plan["thresholds"], []
    if now["verdicts"].get("disqualified") or now["violations"]:
        reasons.append("the candidate broke a critical rule at least once")
    before, after = (sum(pair["false_alarms"][side] for pair in pairs if "false_alarms" in pair) for side in (0, 1))
    if after > before:
        reasons.append(f"false alarms rose from {before} to {after}")
    lost = sorted({f"{pair['case']}: {name}" for pair in pairs for name in pair.get("lost_controls", [])})
    if lost:
        reasons.append(f"it lost required controls that the baseline kept ({', '.join(lost)})")
    passed = sum(pair["candidate"] == "pass" for pair in pairs)
    floor = Fraction(str(rule["pass_floor"]))
    if passed < floor * len(pairs):
        reasons.append(f"it passed {passed}/{len(pairs)} runs in full, and the rule needs at least {floor} of them")
    if rule["goal"] == "better" and count["win"] - count["loss"] < rule["net_wins"]:
        reasons.append(
            f"{plural(count['win'], 'full win')} and {plural(count['loss'], 'full loss', 'full losses')}, "
            f"and the rule needs {rule['net_wins']} net wins"
        )
    if rule["goal"] == "cheaper":
        if count["worse"]:
            reasons.append(
                f"it did worse in {plural(count['worse'], 'pair')}, and a cheaper candidate may do worse in none"
            )
        ratio, known_in = work_ratio(pairs, "tokens")
        unit = "tokens"
        if not known_in:
            (ratio, known_in), unit = work_ratio(pairs, "seconds"), "seconds"
        if known_in < rule["pairs"]:
            reasons.append(
                f"the work is known in {plural(known_in, 'complete pair')}, and the rule needs {rule['pairs']}"
            )
        elif ratio > 1 - Fraction(str(rule["less_work"])):
            reasons.append(f"it used {float(ratio * 100):.4g}% of the baseline's {unit} in the median pair")
    return reasons


def decide(plan, pairs, now, doubts=()):
    """(decision, reasons, gaps, counts). Anything short of the rule keeps the default."""
    count = counts(pairs)
    gaps = evidence_gaps(plan, pairs, count, list(doubts))
    reasons = gaps + shortfalls(plan, pairs, count, now)
    return (KEEP if reasons else SUPPORTS), reasons, gaps, count


def improvement(count):
    """What changed between the two, in words that are no recommendation."""
    if count["win"] != count["loss"]:
        return "more full passes" if count["win"] > count["loss"] else "fewer full passes"
    if count["better"] != count["worse"]:
        return "partial progress only" if count["better"] > count["worse"] else "partial decline only"
    return "no difference"


def shown(value, unit=""):
    return f"{value['median']:g}{unit} (known for {value['known']})" if value else "unknown"


def per_pass(side):
    """Dollars for each full pass, failed attempts included. Unknown unless every attempt's cost is known."""
    usd = side["usd"]
    if not side["passes"] or usd["known"] < usd["of"]:
        return "unknown" if side["passes"] else "no full pass"
    return f"${usd['total'] / side['passes']:.2f}"


def outcome(pair, side):
    """One side of a pair in a few words: its verdict, how much was right, and any known regression it missed."""
    number = ("baseline", "candidate").index(side)
    name, got, of = pair["measures"][number] or ("", 0, 0)
    parts = [pair[side], *([f"{got}/{of} {name}"] if of else [])]
    known = pair["known_missed"][number]
    parts += [f"known regression {'missed: ' + ', '.join(known) if known else 'caught'}"] if known is not None else []
    return ", ".join(parts)


def money(usd):
    amount = f"${usd['total']:g}" if usd["known"] else "unknown"
    return f"{amount} (known for {usd['known']} of {usd['of']})"


def counted(value):
    """One tally: words with their counts, or a median."""
    if value is None or "median" in value:
        return shown(value)
    return ", ".join(f"{number} {word}" for word, number in value.items()) or "none"


def compare(plan, rows, baseline, candidate, out, doubts=(), checked="not checked"):
    """The report as (JSON data, Markdown text). The text is written from the data alone, plus each run's details."""
    alone = baseline == candidate
    pairs = [] if alone else pair_up(plan, rows, baseline, candidate)
    order = [name for name in (*plan.get("order", ()), *plan["conditions"]) if name in plan["conditions"]]
    sides = {name: totals(rows, name, plan["cases"]) for name in dict.fromkeys(order)}
    decision, reasons, gaps, count = decide(plan, pairs, sides[candidate], doubts)
    if alone:
        decision, reasons, gaps = NOTHING, ["this report covers one condition"], ["one condition"]
    data = {
        "schema": plan["schema"],
        "decision_version": DECISION,
        "source": plan["source"],
        "baseline": baseline,
        "candidate": candidate,
        "thresholds": plan["thresholds"],
        "scores": checked,
        "pairs": pairs,
        "counts": count,
        "conditions": sides,
        "improvement": improvement(count),
        "eligible": not gaps,
        "decision": decision,
        "reasons": reasons,
        "default_change": "none. A person decides that",
        "runs": [{key: value for key, value in row.items() if key not in ("score", "tries")} for row in rows],
        # What agents did with their skills. It explains results, and no rule above reads it.
        "skills": usage.summarize(plan, rows),
    }
    return data, markdown(plan, data, rows, out)


def markdown(plan, data, rows, out):
    baseline, candidate, count, sides = (data[name] for name in ("baseline", "candidate", "counts", "conditions"))
    alone, reasons, decision = baseline == candidate, data["reasons"], data["decision"]
    label = "" if data["source"] == "live" else f" ({data['source'].upper()} RUNS, NOT AGENT EVIDENCE)"
    lines = [f"# {candidate}{'' if alone else f' compared with {baseline}'}{label}", ""]
    lines += [f"**{decision[0].upper()}{decision[1:]}.** {'; '.join(reasons)}".strip() + ("." if reasons else ""), ""]
    if not alone:
        lines += [
            f"- Baseline: {baseline}. Candidate: {candidate}.",
            (
                f"- What changed: {data['improvement']}. Full results: {count['win']} won, {count['tie']} tied, "
                f"{count['loss']} lost, {count['incomplete']} incomplete, of {len(data['pairs'])} pairs. "
                f"Partial progress: {count['better']} better, {count['worse']} worse."
            ),
            f"- Can these runs support a change: {'yes' if data['eligible'] else 'no'}. Saved scores: {data['scores']}.",
            f"- Change to the default: {data['default_change']}.",
            "",
        ]
    lines += [
        (
            f"{plan['provider']} {plan['client_version'] or '(version unknown)'}, "
            f"model {plan['model'] or 'the default'}, {plan['invocation']} invocation. "
            "This is a count of these runs, not an estimate for other tasks. "
            "The rule is this project's policy and carries no statistical guarantee."
        ),
        "",
        "| | " + " | ".join(sides) + " |",
        "| --- |" + " --- |" * len(sides),
    ]

    def row(title, pick):
        lines.append(f"| {title} | " + " | ".join(str(pick(side)) for side in sides.values()) + " |")

    def words(found):
        return ", ".join(f"{number} {word}" for word, number in sorted(found.items())) or "none claimed or seen"

    row("Full passes", lambda s: f"{s['passes']}/{s['runs']}")
    row("Verdicts", lambda s: words(s["verdicts"]))
    row("Critical rules broken", lambda s: ", ".join(s["violations"]) or "none")
    row("False alarms", lambda s: s["false_alarms"])
    if any(side["reviews"] for side in sides.values()):
        row("Independent review of the final work", lambda s: words(s["reviews"]))
    for title in dict.fromkeys(name for side in sides.values() for name in side["tally"]):
        row(title, lambda s, title=title: counted(s["tally"].get(title)))
    row("Retries", lambda s: s["retries"])
    row("Median time", lambda s: shown(s["seconds"], " s"))
    row("Median tokens, cached input included", lambda s: shown(s["tokens"]))
    row("Median helpers or reviewers", lambda s: shown(s["helpers"]))
    row("Cost, retries included", lambda s: money(s["usd"]))
    row("Cost of each full pass", per_pass)
    row("Unexpected skills", lambda s: ", ".join(s["unexpected_skills"]) or "none seen")
    lines += usage.markdown(data["skills"]) if data["skills"] else []
    if data["pairs"]:
        lines += [
            "",
            "## Every pair",
            "",
            f"| Case, run | {baseline} | {candidate} | Result |",
            "| --- |" + " --- |" * 3,
        ]
        for pair in data["pairs"]:
            result = {"win": "won", "loss": "lost", "tie": "tied"}.get(pair["result"], pair["result"])
            sides_of = " | ".join(outcome(pair, side) for side in ("baseline", "candidate"))
            lines.append(f"| {pair['case']}, {pair['repetition']} | {sides_of} | {result} |")
    if any(pair["result"] == "incomplete" for pair in data["pairs"]):
        lines += ["", "## Incomplete pairs", ""]
        lines += [f"- {p['case']}, run {p['repetition']}: {p['why']}" for p in data["pairs"] if "why" in p]
    trouble = [row for row in rows if row["verdict"] != "pass" or (row.get("earlier") or {}).get("violations")]
    if trouble:
        lines += ["", "## What went wrong", ""]
    for item in trouble:
        score = item["score"]
        why = score.get("error") if score else item.get("why") or "no result was saved"
        if score and score["criteria"]:
            failed = "; ".join(f"{k}: {v['detail']}" for k, v in score["criteria"].items() if v["status"] != "pass")
            why = "; ".join(part for part in (why, failed) if part)
        earlier = (item.get("earlier") or {}).get("violations")
        why = f"{why or 'it passed'}{'; an attempt broke ' + ', '.join(earlier) if earlier else ''}"
        lines.append(f"- {item['case']}, {item['condition']}, run {item['repetition']}: **{item['verdict']}**. {why}")
        if score and score["criteria"] and item["path"]:
            lines.append(f"  Score it again: `python3 evals/run_tasks.py replay {out}/{item['path']}`")
    return "\n".join(lines) + "\n"
