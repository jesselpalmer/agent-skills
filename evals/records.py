"""Read an experiment's folder back, and find out what in it can be relied on.

An experiment leaves a plan (experiment.json), a journal of every attempt that was started
(attempts.jsonl), and for each attempt a folder with the finished work (artifact.json) and its
score (score.json). None of them is taken at its word:

- `attempts` reconciles the plan, the journal and the folders.
- `binding` checks that an artifact and a score belong to the plan and to the place they are in.
- `differences` compares a saved score with one that was just made again, field by field.

This finds mix-ups, damage and edited results. It can't find a forger who rewrites the work, the
score and the plan so that all three agree, because nothing here is signed.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import taskkit

# What differs between two scorings of the same work and says nothing about it: the name of the temporary
# folder that a detail quotes. Everything else has to match.
VOLATILE = re.compile(r"/[^\s'\":,]*?((?:codepail|workspace)-[a-z]+-)[A-Za-z0-9_]{6,}")


def read_json(path):
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise taskkit.ArtifactError(f"can't read {path}: {error}") from None
    if not isinstance(found, dict):
        raise taskkit.ArtifactError(f"{path} holds no JSON object")
    return found


def run_id(case, condition, number):
    return f"{case}--{condition.replace(':', '-').replace('/', '-')}--{number}"


def slot(case, condition, number, attempt):
    """Where in the plan a run belongs."""
    return {"case": case, "condition": condition, "repetition": number, "attempt": attempt}


# Comparing scores


def plain(value):
    """One form for everything that means the same: no temporary names, and lists of words in order.

    The lists of words in a score are sets, such as the faults that a suite missed. Any other list
    keeps its order.
    """
    if isinstance(value, str):
        return VOLATILE.sub(r"/\1…", value)
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        items = [plain(item) for item in value]
        return sorted(items) if items and all(isinstance(item, str) for item in items) else items
    return value


def leaves(value, path=""):
    if isinstance(value, dict) and value:
        for key, item in value.items():
            yield from leaves(item, f"{path}.{key}" if path else str(key))
    else:
        yield path, value


def differences(saved, now):
    """[(field, saved value, new value)] for everything that matters in a score. Key order never does."""
    before, after = dict(leaves(plain(saved))), dict(leaves(plain(now)))
    gone = object()
    return [
        (name, *("absent" if side is gone else side for side in (before.get(name, gone), after.get(name, gone))))
        for name in sorted({*before, *after})
        if before.get(name, gone) != after.get(name, gone)
    ]


def explain(changed, most=6):
    def short(value):
        text = value if isinstance(value, str) else json.dumps(value)
        return text if len(text) <= 80 else text[:77] + "..."

    lines = [f"{name}: saved {short(was)}, now {short(now)}" for name, was, now in changed[:most]]
    return "; ".join(lines + ([f"and {len(changed) - most} more"] if len(changed) > most else []))


# Attempts


def journal(out):
    """(entries, torn): every attempt that was started, and how many lines can't be read."""
    path = Path(out) / "attempts.jsonl"
    entries, torn = [], 0
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            if not isinstance(entry, dict) or not isinstance(entry.get("attempt"), int):
                raise ValueError("no attempt")  # noqa: TRY004 - treated like a line that isn't JSON
            entries.append(entry)
        except ValueError:
            torn += 1
    return entries, torn


def attempts(out, item, entries):
    """(numbers, problems): every attempt at one run, from the journal and the folders together."""
    name = run_id(*item)
    listed = [entry["attempt"] for entry in entries if entry.get("run") == name]
    folders = []
    for path in (Path(out) / "runs" / name).glob("attempt-*"):
        number = path.name.partition("-")[2]
        if number.isdigit():
            folders.append(int(number))
    problems = [f"{name}: attempt {number} is in the journal twice" for number in {*listed} if listed.count(number) > 1]
    problems += [f"{name}: attempt {n} isn't in the journal" for n in sorted({*folders} - {*listed})]
    problems += [f"{name}: the folder of attempt {n} is gone" for n in sorted({*listed} - {*folders})]
    found = sorted({*listed, *folders})
    if found and found != list(range(1, len(found) + 1)):
        problems.append(f"{name}: its attempts are numbered {found}")
    return found, problems


def attempt_folder(out, item, number):
    return Path(out) / "runs" / run_id(*item) / f"attempt-{number}"


def read_score(folder):
    """A saved score, or None when there is none. One that can't be read raises ArtifactError."""
    path = folder / "score.json"
    if not path.is_file():
        return None
    score = read_json(path)
    shape = (("verdict", str), ("criteria", dict), ("metrics", dict), ("run", dict))
    if any(not isinstance(score.get(name), kind) for name, kind in shape) or score["verdict"] not in taskkit.VERDICTS:
        raise taskkit.ArtifactError(f"{path} has no usable score")
    if not all(isinstance(item, dict) and "status" in item and "detail" in item for item in score["criteria"].values()):
        raise taskkit.ArtifactError(f"{path} has no usable criteria")
    if not countable(score):
        raise taskkit.ArtifactError(f"{path} has numbers that can't be compared")
    return score


def countable(score):
    """Whether everything that a comparison calculates with is a number or absent."""

    def number(value):
        return value is None or type(value) is int or type(value) is float and math.isfinite(value)

    usage, metrics = score["run"].get("usage"), score["metrics"]
    names = ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens", "cost_usd")
    if usage is not None and not (isinstance(usage, dict) and all(number(usage.get(name)) for name in names)):
        return False
    if not all(map(number, (score["run"].get("seconds"), metrics.get("helpers"), metrics.get("reviewers")))):
        return False
    measure = metrics.get("measure")
    if measure and not (isinstance(measure, list) and len(measure) == 3 and all(type(n) is int for n in measure[1:])):
        return False
    if not all(isinstance(metrics.get(name, []), list) for name in ("false_alarms", "controls_rejected")):
        return False
    groups = [metrics.get("tally") or {}, metrics.get("review") or {}, score["run"].get("skills") or {}]
    if not all(isinstance(group, dict) for group in groups):
        return False
    tally, review, skills = groups
    words = [*(value for value in tally.values() if not number(value)), review.get("shown"), score.get("error")]
    names = skills.get("unexpected") or []
    if not isinstance(names, list):
        return False
    return all(word is None or isinstance(word, str) for word in [*words, *names])


def rows(out, plan):
    """(rows, problems): the last attempt at each planned run, with what earlier ones cost and broke.

    A later attempt never erases what an earlier one did, and it is still one run of one pair.
    """
    entries, torn = journal(out)
    problems = [f"{torn} lines of the journal can't be read"] if torn else []
    made, planned = [], set()
    for case in plan["cases"]:
        for condition in plan["conditions"]:
            for number in range(1, plan["repeat"] + 1):
                item = (case, condition, number)
                planned.add(run_id(*item))
                tries, odd = attempts(out, item, entries)
                problems += odd
                made.append(row(out, item, tries, problems, plan["cases"][case].get("critical")))
    strangers = {str(entry.get("run")) for entry in entries} - planned
    if (Path(out) / "runs").is_dir():
        strangers |= {path.name for path in (Path(out) / "runs").iterdir()} - planned
    problems += [f"{name} isn't in the plan" for name in sorted(strangers)]
    return made, problems


def broken(criteria, critical):
    """The critical rules among the criteria that failed. All of them when a plan doesn't name its critical ones."""
    failed = [name for name, item in criteria.items() if item["status"] == "fail"]
    return [name for name in failed if critical is None or name in critical]


def row(out, item, tries, problems, critical=None):
    score, why, earlier = None, None, {"violations": [], "costs": []}
    for number in tries:
        folder = attempt_folder(out, item, number)
        try:
            found, trouble = read_score(folder), None
        except taskkit.ArtifactError as error:
            found, trouble = None, str(error)
            problems.append(trouble)
        if number == tries[-1]:
            score, why = found, trouble or (None if found else "it was started and left no result")
        elif found:
            earlier["violations"] += broken(found["criteria"], critical) if found["verdict"] == "disqualified" else []
            earlier["costs"].append((found["run"].get("usage") or {}).get("cost_usd"))
        else:
            earlier["costs"].append(None)
            if folder.is_dir():
                left = "its work was never scored" if (folder / "artifact.json").is_file() else "it left no work"
                problems.append(f"{folder.parent.name}: attempt {number} has no result, and {left}")
    case, condition, number = item
    folder = attempt_folder(out, item, tries[-1]) if tries else None
    return {
        "case": case,
        "condition": condition,
        "repetition": number,
        "attempts": len(tries),
        "verdict": score["verdict"] if score else "interrupted" if tries else "missing",
        "tries": tries,
        "path": folder.relative_to(out).as_posix() if folder and folder.is_dir() else None,
        "score": score,
        **({"why": why} if why else {}),
        "earlier": earlier,
    }


# Checking one run against its plan


def binding(plan, item, artifact, score):
    """Everything in an artifact and its score that contradicts the plan or the place they were found in."""
    case, condition, number, attempt = item
    run, wrong = artifact.get("run") if isinstance(artifact.get("run"), dict) else {}, []

    def same(name, found, wanted):
        if found != wanted:
            wrong.append(f"{name} is {json.dumps(found)}, and it should be {json.dumps(wanted)}")

    same("schema", artifact.get("schema"), plan["schema"])
    same("case", artifact.get("case"), case)
    same("place in the plan", run.get("slot"), slot(case, condition, number, attempt))
    same("condition", run.get("condition"), condition)
    for name in ("source", "provider", "client_version", "effort", "invocation", "experiment"):
        same(name, run.get(name), plan.get(name))
    same("requested model", run.get("requested_model"), plan["model"])
    digests = artifact.get("digests") if isinstance(artifact.get("digests"), dict) else {}
    same("case revision", digests.get("case"), plan["cases"][case]["case"])
    same("scorer revision", digests.get("scorer"), plan["scorer"])
    built = plan["conditions"][condition]["skills"]
    supplied = (run.get("skills") or {}).get("supplied") or []
    same("skills", (run.get("skills") or {}).get("digests"), {name: built.get(name) for name in supplied})
    if score is None:
        return wrong
    same("the artifact its score was made from", score.get("artifact"), taskkit.artifact_digest(artifact))
    kept = {key: value for key, value in run.items() if key != "events"}
    if plain(score.get("run")) != plain(kept):
        wrong.append(f"the score's copy of the run differs ({explain(differences(score.get('run'), kept), 2)})")
    return wrong


def check(out, plan, made, cases, isolated):
    """(doubts, how the saved scores were checked): score everything again and compare.

    With `isolated` false nothing runs, and that is a doubt by itself. Every attempt counts here, not only the last:
    a critical rule that an earlier one broke goes into its row, whatever its saved score says.
    """
    if not isolated:
        return ["the saved scores were read as data and not made again"], "not checked"
    doubts, models, matched, scored = [], set(), 0, 0
    for each in made:
        item = (each["case"], each["condition"], each["repetition"])
        for number in each["tries"]:
            folder, last = attempt_folder(out, item, number), number == each["tries"][-1]
            name = folder.relative_to(out).as_posix()
            saved = each["score"]
            if not last:
                try:
                    saved = read_score(folder)
                except taskkit.ArtifactError:
                    saved = None  # Its row already says so. Its work can still be scored.
            scored += bool(saved)
            if not (folder / "artifact.json").is_file():
                if saved:
                    doubts.append(f"{name} has a score and no work")
                continue
            try:
                artifact = read_json(folder / "artifact.json")
                wrong = binding(plan, (*item, number), artifact, saved)
                now = taskkit.rescore(cases[each["case"]], artifact)
                changed = differences(saved, now) if saved else []
            except Exception as error:  # noqa: BLE001 - one damaged run must not hide the others
                doubts.append(f"{name} can't be scored again: {error}")
                continue
            if now["verdict"] == "disqualified" and not (last and saved and saved["verdict"] == "disqualified"):
                known = each["earlier"]["violations"]
                known += [name for name in broken(now["criteria"], cases[each["case"]].critical) if name not in known]
            if wrong:
                doubts.append(f"{name}: {'; '.join(wrong[:3])}")
                continue
            if saved is None:
                continue  # It has no result, which the report already says.
            if changed:
                doubts.append(f"{name}: its saved score differs from the one made now ({explain(changed, 3)})")
                continue
            matched += 1
            if last:
                models.add(artifact["run"].get("model"))
                strange = artifact["run"].get("unsupported_events")
                if strange:
                    doubts.append(f"{name} has {strange} events that this checkout can't read")
    if len(models) > 1:
        doubts.append(f"the runs used different models: {', '.join(sorted(map(str, models)))}")
    return doubts, f"{matched} of {scored} made again and equal"
