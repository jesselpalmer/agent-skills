"""Whether skills were there and whether agents used them, kept apart from how the work turned out.

Three questions that are easy to mix up:

- Available: did the client list the skill when it started? Files in a folder don't show that.
- Used: what did the agent do first, and did it load the skill at any time? Nobody asked it to.
- Result: the scorer answers that from the work alone. It never looks here.

A client that doesn't say, or a record with holes, gives "unknown". A skill that was seen loading in such
a record was still loaded. One that wasn't seen may have been, so it is unknown and never "no".
"""

import conditions
import harness
import providers

YES, NO, UNKNOWN = "yes", "no", "unknown"
# What a client can do that is no action of the lead: what its helpers report back.
REPORTS = ("agent-end", "agent-launched")
FIRST = (
    ("relevant", "the relevant skill"),
    ("prerequisite", "a skill it depends on"),
    ("other-codepail", "another Codepail skill"),
    ("foreign", "a skill from elsewhere"),
    ("other-tool", "another tool"),
    ("no-tool", "no tool at all"),
    (UNKNOWN, "unknown"),
)


def ours(names):
    return {harness.skill_name(name) for name in names or ()} & set(harness.SKILL_NAMES)


def observe(outcome):
    """What one run's events say about skills. Only for a client whose output shows them, and one agent's run."""
    events = outcome.events or []
    acts = [event for event in events if event.get("actor") == "lead" and event["kind"] not in REPORTS]
    first = None
    if acts:
        first = {"kind": acts[0]["kind"], "skill": acts[0]["detail"] if acts[0]["kind"] == "skill" else None}
    elif outcome.complete:
        first = {"kind": "none", "skill": None}
    # An event that can't be read may have come before the first one that can. A run that was cut short has its start.
    readable = set(outcome.gaps) <= {providers.UNFINISHED}
    return {
        "complete": outcome.complete,
        "first": first if readable else None,
        "loads": [
            {
                "skill": event["detail"],
                "via": event.get("via"),
                "source": event.get("source"),
                "by": "lead" if event.get("actor") == "lead" else "helper",
                "worked": event.get("outcome") != "failed",
            }
            for event in events
            if event["kind"] == "skill"
        ],
    }


def classify(skill, run):
    """One run's answers: available, first action, loaded, and Codepail skills that nobody supplied."""
    skills = run.get("skills") or {}
    seen, listed, supplied = skills.get("observed"), skills.get("listed"), set(skills.get("supplied") or ())
    loaded = {load["skill"] for load in (seen or {}).get("loads", ()) if load["worked"]}
    codepail = ours(loaded)
    wanted = {skill} if skill else set(harness.SKILL_NAMES)
    needed = set(conditions.required(skill)) - wanted if skill else set()

    def answer(found):
        return YES if found else NO if seen and seen["complete"] else UNKNOWN

    first = (seen or {}).get("first")
    if not first:
        kind = UNKNOWN
    elif first["kind"] == "none":
        kind = "no-tool"
    elif first["kind"] != "skill":
        kind = "other-tool"
    elif first["skill"] in wanted:
        kind = "relevant" if skill else "other-codepail"
    elif first["skill"] in needed:
        kind = "prerequisite"
    else:
        kind = "other-codepail" if first["skill"] in harness.SKILL_NAMES else "foreign"
    available = UNKNOWN if listed is None else YES if wanted & set(listed) else NO
    relevant = answer(codepail & wanted)
    missed = UNKNOWN if UNKNOWN in (available, relevant) else YES if (available, relevant) == (YES, NO) else NO
    strange = (ours(listed) | codepail) - supplied
    return {
        "available": available,
        "first": kind,
        "loaded": relevant,
        "missed": missed,
        "prerequisite": answer(codepail & needed),
        "other": answer(codepail - wanted - needed),
        # Text that a condition didn't supply reached the agent some other way, so the condition isn't what it says.
        "contaminated": sorted(strange),
        "clean": NO if strange else YES if answer(strange) == NO and listed is not None else UNKNOWN,
    }


def tally(values):
    return {name: list(values).count(name) for name in dict.fromkeys(values)}


def summarize(plan, rows):
    """The numbers for the report, or None when no saved run was given a home folder of its own. A client that can't show skills gives unknown."""
    if not any((row["score"] or {}).get("run", {}).get("skills") for row in rows):
        return None
    if any("skill" not in case for case in plan["cases"].values()):
        return None
    runs, sides = [], {}
    for row in rows:
        skill = plan["cases"][row["case"]]["skill"]
        # A run that left no result is still one of the runs, and nothing is known about it.
        found = classify(skill, row["score"]["run"] if row["score"] else {})
        runs.append(
            {**{key: row[key] for key in ("case", "condition", "repetition", "verdict")}, "skill": skill, **found}
        )
    for name in dict.fromkeys(run["condition"] for run in runs):
        mine = [run for run in runs if run["condition"] == name]
        tasks = [run for run in mine if run["skill"]]
        controls = [run for run in mine if not run["skill"]]
        sides[name] = {
            "tasks": len(tasks),
            "available": tally([run["available"] for run in tasks]),
            "first": tally([run["first"] for run in tasks]),
            "loaded": tally([run["loaded"] for run in tasks]),
            "missed": tally([run["missed"] for run in tasks]),
            "prerequisite": tally([run["prerequisite"] for run in tasks]),
            "other": tally([run["other"] for run in tasks]),
            "controls": len(controls),
            "needless": tally([run["loaded"] for run in controls]),
            "runs": len(mine),
            "clean": tally([run["clean"] for run in mine]),
            "outcomes": {
                state: tally([run["verdict"] for run in tasks if run["loaded"] == state])
                for state in (YES, NO, UNKNOWN)
                if any(run["loaded"] == state for run in tasks)
            },
        }
    asked = {}
    for row in rows:
        if row["score"]:
            asked.setdefault(row["case"], set()).add(row["score"]["run"].get("request"))
    known = [found for found in asked.values() if None not in found]
    same = UNKNOWN if len(known) < len(asked) else YES if all(len(found) == 1 for found in known) else NO
    return {"conditions": sides, "runs": runs, "same_request": same}


def share(counts, name, of):
    unknown = counts.get(UNKNOWN, 0)
    return f"{counts.get(name, 0)}/{of}" + (f" ({unknown} unknown)" if unknown else "")


def markdown(data):
    """The report's section. The scorer's results are elsewhere, and nothing here changes them or the decision."""
    sides = data["conditions"]
    lines = ["", "## Skills: available, used, and how the work turned out", ""]
    lines += [f"Every run of a case got the same request, byte for byte: {data['same_request']}.", ""]
    dirty = [run for run in data["runs"] if run["contaminated"]]
    for run in dirty:
        lines.append(
            f"- **Contaminated:** {run['case']}, {run['condition']}, run {run['repetition']} had "
            f"{', '.join(run['contaminated'])}, which its condition doesn't supply. Don't read its pair as with and without."
        )
    lines += [""] if dirty else []
    lines += ["| | " + " | ".join(sides) + " |", "| --- |" + " --- |" * len(sides)]

    def row(title, pick):
        lines.append(f"| {title} | " + " | ".join(str(pick(side)) for side in sides.values()) + " |")

    if any(side["tasks"] for side in sides.values()):
        row("Relevant skill listed by the client", lambda s: share(s["available"], YES, s["tasks"]))
        for name, title in FIRST:
            if any(name in side["first"] for side in sides.values()):
                row(f"First action: {title}", lambda s, name=name: f"{s['first'].get(name, 0)}/{s['tasks']}")
        row("Relevant skill loaded at any time", lambda s: share(s["loaded"], YES, s["tasks"]))
        row("Listed and never loaded", lambda s: share(s["missed"], YES, s["tasks"]))
        row("Loaded a skill it depends on", lambda s: share(s["prerequisite"], YES, s["tasks"]))
        row("Loaded another Codepail skill", lambda s: share(s["other"], YES, s["tasks"]))
    row("Free of Codepail skills that it shouldn't have", lambda s: share(s["clean"], YES, s["runs"]))
    if any(side["controls"] for side in sides.values()):
        row("Ordinary requests that loaded a Codepail skill", lambda s: share(s["needless"], YES, s["controls"]))
    split = []
    titles = {YES: "loaded the relevant skill", NO: "didn't load it", UNKNOWN: "left no complete record"}
    for name, side in sides.items():
        for state, verdicts in side["outcomes"].items():
            counted = ", ".join(f"{number} {verdict}" for verdict, number in sorted(verdicts.items()))
            split.append(f"- {name}, runs that {titles[state]}: {counted}.")
    note = (
        "Every planned run counts in the results above, whatever it loaded. Runs that chose to load a skill differ "
        "from those that didn't in more than the skill, so this split explains a result and doesn't measure one."
    )
    return [*lines, *(["", *split] if split else []), "", note]
