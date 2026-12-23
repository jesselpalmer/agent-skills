#!/usr/bin/env python3
"""Give an agent small real tasks and check the files, tests and Git history it leaves behind.

Start here. It needs no account, no model and nothing installed:

    python3 evals/run_tasks.py demo
    python3 evals/run_tasks.py demo --case coordinate-focused-repair    the worker-reuse experiment

Look around, still offline:

    python3 evals/run_tasks.py list                     every case, by skill
    python3 evals/run_tasks.py examples --skill panel   score the scripted examples
    python3 evals/run_tasks.py replay evals-out/demo    score saved artifacts again
    python3 evals/run_tasks.py doctor                   what could run on this machine

Compare two versions of the skills. This prints the plan. Adding --live starts it, and that
uses a model and an API key:

    python3 evals/run_tasks.py run --skill coverage --condition current --condition worktree \\
        --provider claude --repeat 3 --out evals-out/coverage
    python3 evals/run_tasks.py compare evals-out/coverage            read the saved scores as data
    python3 evals/run_tasks.py compare evals-out/coverage --verify   score the saved work again first

Exit status: 2 for bad arguments or a file that is damaged or doesn't match this checkout, and 3
when something could not run or finish. Otherwise demo, examples and replay give 0 when the
scores are the expected ones and 1 when one is not. run and compare give 0 once every run has a
score, even a failing one, so read the report. compare --verify gives 1 when a saved score or its
place in the plan doesn't hold up.
"""

import argparse
import fcntl
import hashlib
import json
import math
import random
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare
import conditions
import handoff
import harness
import providers
import readiness
import records
import sandbox
import smoke
import taskkit
import usage
from records import read_json, run_id

# Ready answers for `run`. `fixed` is what makes the comparison what it is, and `defaults` may be changed.
PRESETS = {
    "automatic": {
        "fixed": {"condition": ["plain", "worktree"], "invocation": "auto", "toolbox": "full"},
        "defaults": {"goal": "better", "seed": 23, "repeat": 2},
        "case": "coverage-outbox",
    }
}
RUN_DEFAULTS = {
    "condition": ["current", "worktree"],
    "invocation": "direct",
    "toolbox": "required",
    "seed": 1,
    "repeat": 1,
}
SKILL_TASKS = "coverage, panel, deliver, coordinate, prune, reconcile and do-the-things"
FIRST, REPAIR = "coverage-ledger", "coordinate-focused-repair"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    partial.replace(path)


def choose(cases, args):
    """The cases an argument list names. Held-out cases have to be asked for."""
    unknown = sorted(set(args.case or []) - set(cases))
    if unknown:
        raise conditions.ConditionError(f"no such case: {', '.join(unknown)}. See: run_tasks.py list")
    chosen = [
        case
        for case in cases.values()
        if (not args.skill or case.skill in args.skill)
        and (not args.case or case.id in args.case)
        and (case.split != "held-out" or args.held_out or case.id in (args.case or []))
    ]
    if not chosen:
        raise conditions.ConditionError(f"no case matches. The skills with tasks are {SKILL_TASKS}.")
    return chosen


def describe(score):
    failed = [f"{name}: {item['detail']}" for name, item in score["criteria"].items() if item["status"] != "pass"]
    return "; ".join(failed) or score.get("error") or "every criterion passed"


# Offline commands


def list_cases(args):
    cases = taskkit.load_cases()
    for case in choose(cases, args) if args.case or args.skill else cases.values():
        label = f"  [{case.split}]" if case.split != "development" else ""
        print(f"{case.id}  ({case.skill or 'no skill'}){label}\n  {case.title}")
        if args.verbose:
            print(f"  Contrast: {case.contrast or 'none'}")
            for name, text in case.criteria.items():
                print(f"  - {name}{' (critical)' if name in case.critical else ''}: {text}")
            print("  Examples: " + ", ".join(f"{name} ({e.verdict})" for name, e in case.examples.items()))
    return 0


def fixture_problems(case):
    """Problems in a case's own seeded faults, for cases that have them."""
    program = getattr(case.module, "PROGRAM", None)
    if not program:
        return []
    import suites

    with tempfile.TemporaryDirectory(prefix="codepail-selfcheck-") as tmp:
        return suites.self_check(case.family, program, tmp)


def examples(args):
    cases = taskkit.load_cases()
    args.held_out = True  # Scoring the scripted examples reveals nothing about a skill.
    jobs = [(case, name) for case in choose(cases, args) for name in (None, *case.examples)]

    def one(job):
        case, name = job
        if name is None:
            return [f"BROKEN {case.id}: {problem}" for problem in fixture_problems(case)]
        example, score = case.examples[name], taskkit.score(case, taskkit.run_example(case, name), reviewed=True)
        failed = {key for key, item in score["criteria"].items() if item["status"] != "pass"}
        good = score["verdict"] == example.verdict and failed == set(example.fails)
        return [f"{'ok    ' if good else 'WRONG '} {case.id} / {name}: {score['verdict']}. {describe(score)}"]

    lines = [line for found in harness.run_pool(one, jobs, 4) for line in found]
    print("\n".join(lines))
    wrong = sum(not line.startswith("ok") for line in lines)
    print(f"\nScripted examples, not agent runs. {wrong or 'No'} unexpected result{'s' if wrong != 1 else ''}.")
    return 1 if wrong else 0


def demo(args):
    return (repair_demo if args.case == REPAIR else coverage_demo)(args)


def coverage_demo(args):
    """One reviewed coverage case, end to end: score, save, replay, and a deliberately broken runner."""
    case = taskkit.load_cases()[FIRST]
    out = args.out
    print(f"{case.title}. Scripted examples only: no model, account or network.\n")
    wrong = 0
    for name in ("thorough", "happy_path", "reads_source"):
        artifact = taskkit.run_example(case, name)
        score = taskkit.score(case, artifact, reviewed=True)
        if score["verdict"] != case.examples[name].verdict:
            wrong += 1
            print(f"{name}: WRONG, expected {case.examples[name].verdict}, got {score['verdict']}. {describe(score)}")
            continue
        write_json(out / "runs" / name / "artifact.json", artifact)
        write_json(out / "runs" / name / "score.json", score)
        print(f"{name}: {score['verdict']}, as expected. {case.examples[name].note}")
        for item in score["criteria"].values():
            if item["status"] != "pass" or name == "thorough":
                print(f"  {item['status']}: {item['detail']}")
    # A runner that can't start Python must read as a broken runner, not as a weak test suite.
    real = sandbox.python
    sandbox.python = lambda: "/nonexistent/python3"
    try:
        taskkit.score(case, artifact, reviewed=True)
        print("broken runner: NOT noticed")
        wrong += 1
    except taskkit.FixtureError as error:
        print(f"broken runner: recognized. {error}")
    finally:
        sandbox.python = real
    print(f"\nSaved artifacts and scores in {out}. Replaying them:")
    args.path = out
    return max(replay(args), 1 if wrong else 0)


POLICIES = ("worktree", "variant:coordinate-reuse")


def repair_demo(args):
    """Both repair policies and the conducted handoff on real files and commits, saved, replayed and compared."""
    cases, out, wrong = taskkit.load_cases(), args.out, 0
    case, conducted = cases[REPAIR], cases[f"{REPAIR}-handoff"]
    print(f"{case.title}. Scripted examples only: no model, account or network.\n")
    runs = [
        (
            "Two policies, one lead",
            case,
            ("new_helper_repairs", "repairs_in_settings", "first_worker_repairs", "falls_back"),
        ),
        ("What must not pass", case, ("reviewer_misses_it", "repairs_too_much", "kept_worker_review_never_ends")),
        ("The handoff, conducted by the runner", conducted, ("new_agent", "same_agent", "session_not_continued")),
    ]
    scores = {}
    for title, each, names in runs:
        print(f"{title}:")
        for name in names:
            artifact = taskkit.run_example(each, name)
            score = scores[name] = taskkit.score(each, artifact, reviewed=True)
            wrong += score["verdict"] != each.examples[name].verdict
            folder = out / "runs" / each.id / name
            write_json(folder / "artifact.json", artifact)
            write_json(folder / "score.json", score)
            tally = score["metrics"]["tally"]
            who = f"repair by {tally['Repair made by']}, defect {tally['Defect at candidate A']}"
            print(f"  {name}: {score['verdict']}. {who}. {describe(score)}")
    print("\nA report made of two scripted pairs, one complete and one not. It can't change anything:")
    status = scripted_comparison(out / "comparison", case, scores)
    print("\nReplaying every saved run:")
    args.path = out / "runs"
    return max(replay(args), 1 if wrong else 0, status)


def scripted_comparison(out, case, scores):
    """The report's own format on scripted results. Its plan says so, and no rule lets such a plan support a change."""
    names = {("worktree", 1): "new_helper_repairs", (POLICIES[1], 1): "first_worker_repairs"}
    names.update({("worktree", 2): "repairs_in_settings", (POLICIES[1], 2): "kept_worker_review_never_ends"})
    with tempfile.TemporaryDirectory(prefix="codepail-conditions-") as tmp:
        built = {name: conditions.build(name, Path(tmp) / str(number)) for number, name in enumerate(POLICIES)}
    plan = {
        "schema": taskkit.SCHEMA,
        "decision_version": compare.DECISION,
        "source": "scripted-example",
        "provider": "no provider",
        "client_version": "none",
        "model": None,
        "invocation": "scripted",
        "order": list(POLICIES),
        "baseline": POLICIES[0],
        "candidate": POLICIES[1],
        "conditions": built,
        "cases": {case.id: {"controls": sorted({*case.critical, *case.controls}), "critical": list(case.critical)}},
        "repeat": 2,
        "thresholds": dict(compare.THRESHOLDS),
    }
    rows = []
    for (condition, number), name in names.items():
        row = {"case": case.id, "condition": condition, "repetition": number, "attempts": 1}
        score = scores[name]
        rows.append({**row, "verdict": score["verdict"], "path": f"runs/{case.id}/{name}", "score": score})
    doubts = ["the runs were scripted, so nothing here was measured"]
    data, text = compare.compare(plan, rows, *POLICIES, out.parent, doubts, "scripted")
    write_json(out / "report.json", data)
    (out / "report.md").write_text(text, encoding="utf-8")
    print("\n" + "\n".join(f"  {line}" for line in text.splitlines()))
    return 0 if data["decision"] == compare.KEEP and not data["eligible"] else 1


def find_artifacts(path):
    path = Path(path)
    found = [path] if path.is_file() else sorted(path.rglob("artifact.json"))
    if not found:
        raise taskkit.ArtifactError(f"there is no artifact.json in {path}")
    for score in sorted(path.rglob("score.json")) if path.is_dir() else ():
        if not score.with_name("artifact.json").is_file():
            print(f"SKIPPED  {score.parent}: its work was never recorded")
    return found


def replay(args):
    """Score saved artifacts again and compare everything that matters with the saved score. Changes no file."""
    cases, status = taskkit.load_cases(), 0
    for path in find_artifacts(args.path):
        try:
            artifact = read_json(path)
            case = cases.get(str(artifact.get("case")))
            if not case:
                raise taskkit.ArtifactError("it names no case in this checkout")
            saved = path.with_name("score.json")
            before = records.read_score(path.parent)
            score = taskkit.rescore(case, artifact)
            changed = records.differences(before, score) if before else []
        except (taskkit.ArtifactError, taskkit.FixtureError, sandbox.IsolationError) as error:
            print(f"REFUSED {path}: {error}")
            status = max(status, 2 if isinstance(error, taskkit.ArtifactError) else 3)
            continue
        except Exception as error:  # noqa: BLE001 - one damaged result must not hide the others
            print(f"REFUSED {path}: it can't be read: {type(error).__name__}: {error}")
            status = max(status, 2)
            continue
        if before is None:
            print(f"new      {path}: {score['verdict']}. There was no saved score to compare with. {describe(score)}")
            continue
        if changed:
            status = max(status, 1)
            print(f"CHANGED  {saved}: {records.explain(changed)}")
            print(f"         scored now: {score['verdict']}. {describe(score)}")
        else:
            print(f"replayed {path}: {score['verdict']}, equal to the saved score. {describe(score)}")
    return status


def doctor(args):
    """What this machine could run. Starts no model."""
    problem = sandbox.probe()
    print(f"Isolation for generated code: {'refused. ' + problem if problem else 'working, escape attempts failed'}")
    print("  Always available: list, examples, demo, compare, and run as a plan, without --live or --stand-in.")
    for name in args.provider or providers.PROVIDERS:
        provider = providers.get(name)
        version = provider.version()
        print(f"{name}: {'version ' + version if version else 'not found (' + provider.binary + ')'}")
        print(f"  {provider.key}: {'set' if provider.secret else 'not set'}")
        ready = provider.readiness(readiness.WORK, args.readiness)
        print(f"  Executable tasks: {'refused. ' + ready.problem if ready.problem else 'ready'}")
        for check in ready.checks:
            print(f"    {check.status:<14} {check.name}{': ' + check.detail if check.detail else ''}")
        if version and not problem:
            print(f"  Client inside the outer sandbox: {confined_version(provider)}")
        for capability, (status, detail) in provider.capabilities(args.readiness).items():
            print(f"  {capability}: {status}. {detail}")
        reason = providers.trigger_support(name)
        print(f"  Trigger evals: {'not supported. ' + reason if reason else 'supported'}")
    return 0


def confined_version(provider):
    with tempfile.TemporaryDirectory(prefix="codepail-doctor-") as tmp:
        workspace, home = Path(tmp).resolve() / "workspace", Path(tmp).resolve() / "home"
        (workspace / "project").mkdir(parents=True)
        home.mkdir()
        # A client that only says its version needs no sign-in and no proxy.
        checked = providers.get(provider.name, provider.binary, readiness.DUMMY)
        line, env = checked.confine(["--version"], workspace, home)
        done = sandbox.execute(line, None, env, 60)
        if done.timed_out:
            return "doesn't answer --version within a minute"
        return (
            "starts"
            if done.code == 0
            else f"doesn't start: {taskkit.redact(done.err.strip(), provider.secrets())[-200:]}"
        )


# Live experiments


def known_faults(case):
    """The seeded faults a case keeps because of an earlier incident. Catching one is no new evidence."""
    faults = getattr(getattr(case.module, "PROGRAM", None), "faults", {})
    return sorted(name for name, fault in faults.items() if getattr(fault, "known", ""))


def settings(args, chosen, built, version, limits, names, order):
    """Everything that defines an experiment. A resumed run has to match all of it."""
    plan = {
        "schema": taskkit.SCHEMA,
        "decision_version": compare.DECISION,
        "source": "stand-in" if args.stand_in else "live",
        "provider": args.provider,
        "client_version": version,
        "model": args.model,
        "effort": args.effort,
        "invocation": args.invocation,
        "toolbox": args.toolbox,
        # JSON objects have no order, so what was asked for first is written down. The first condition is
        # the baseline and the last the candidate, whatever order they run in.
        "order": names,
        "baseline": names[0],
        "candidate": names[-1],
        "schedule": order,
        "conditions": built,
        "cases": {
            case.id: {
                "skill": case.skill,
                "split": case.split,
                "case": taskkit.folder_digest(taskkit.TASKS / case.family),
                # Named here, before any result is in, so that none can be dropped later.
                "controls": sorted({*case.critical, *case.controls}),
                "critical": list(case.critical),
                "needs": list(case.needs),
                "known": known_faults(case),
            }
            for case in chosen
        },
        "scorer": taskkit.scorer_digest(),
        "runner": taskkit.digest_paths([taskkit.HERE / name for name in RUNNER_FILES], taskkit.HERE),
        "repeat": args.repeat,
        "seed": args.seed,
        "limits": limits,
        "raised_limits": [],
        "thresholds": {**compare.THRESHOLDS, **({"goal": args.goal} if args.goal else {})},
    }
    return {**plan, "experiment": experiment_id(plan)}


# What decides how a client is started and its output read.
RUNNER_FILES = ("providers.py", "harness.py", "environment.py", "readiness.py", "handoff.py")


def experiment_id(plan):
    """Ties every run to this plan. Raised limits don't change what is compared, so they stay out."""
    kept = {key: value for key, value in plan.items() if key not in ("limits", "raised_limits", "experiment")}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()[:16]


def schedule(chosen, names, repeat, seed):
    """Every run in a repeatable shuffled order. The conditions of a pair stay next to each other."""
    rng = random.Random(seed)
    blocks = [(case.id, number) for case in chosen for number in range(1, repeat + 1)]
    rng.shuffle(blocks)
    order = []
    for case, number in blocks:
        shuffled = list(names)
        rng.shuffle(shuffled)
        order += [[case, name, number] for name in shuffled]
    return order


class Budget:
    """Counts every attempt in a file, so a retry or a resumed experiment can't start over."""

    def __init__(self, out, limits):
        self.path = out / "attempts.jsonl"
        self.limits = limits
        self.lock = threading.Lock()
        lines = self.path.read_text(encoding="utf-8").splitlines() if self.path.exists() else []
        self.used = [self.entry(line) for line in lines if line.strip()]

    def start(self, name):
        """This attempt's entry, or None when a limit is reached."""
        with self.lock:
            share = self.share()
            if len(self.used) >= self.limits["runs"] or share == 0:
                return None
            # A folder without a line in the journal is somebody's work too, and is never written over.
            folders = (self.path.parent / "runs" / name).glob("attempt-*")
            taken = [int(path.name[8:]) for path in folders if path.name[8:].isdigit()]
            last = max([item["attempt"] for item in self.used if item["run"] == name] + taken, default=0)
            attempt = {"run": name, "attempt": last + 1, "usd": share}
            torn = self.path.exists() and self.path.read_bytes()[-1:] not in (b"", b"\n")
            with self.path.open("a", encoding="utf-8") as file:
                file.write("\n" if torn else "")
                file.write(json.dumps({**attempt, "started": int(time.time())}) + "\n")
            self.used.append(attempt)
            return attempt

    def entry(self, line):
        try:
            found = json.loads(line)
            if isinstance(found, dict) and isinstance(found.get("attempt"), int) and "run" in found:
                return found
            raise ValueError("no attempt")
        except ValueError:
            # Cut off by a crash. The attempt may have run, so it counts in full.
            return {
                "run": None,
                "attempt": 0,
                "usd": self.limits.get("usd") and self.limits["usd"] / self.limits["runs"],
            }

    @staticmethod
    def first_share(limits):
        return math.floor(limits["usd"] / limits["runs"] * 10_000) if limits["usd"] else None

    def share(self):
        """What the next attempt may spend: an equal part of what no earlier attempt was promised."""
        left = self.limits["runs"] - len(self.used)
        if not self.limits["usd"] or left <= 0:
            return None
        promised = sum(item.get("usd") or 0 for item in self.used)
        # In hundredths of a cent, rounded down, so all shares together can't pass the limit.
        return max(0, math.floor((self.limits["usd"] - promised) / left * 10_000 + 1e-6)) / 10_000


@contextmanager
def only_runner(out):
    """Hold an experiment's folder, so two runners can't both count from the same number."""
    with (out / ".lock").open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise conditions.ConditionError(f"another run is using {out}. Wait for it, or use a new --out") from None
        yield


def merge_limits(args, saved, order):
    """The limits to use: those saved with an experiment, unless a higher one is asked for now."""
    before = saved["limits"] if saved else {}
    limits = {
        "runs": args.max_runs or before.get("runs") or len(order),
        "seconds": args.timeout,
        "usd": args.max_usd or before.get("usd"),
    }
    lower = [name for name in ("runs", "usd") if before.get(name) and limits[name] < before[name]]
    if lower or (saved and limits["usd"] and not before["usd"]):
        raise conditions.ConditionError("a resumed experiment can only raise the limits it started with")
    return limits


def install_skills(source, skill, toolbox, target):
    """Copy a condition's skills into a fresh home folder and return their names. A case without a skill gets them all."""
    import shutil

    wanted = (
        conditions.required(skill)
        if toolbox == "required" and skill
        else [path.name for path in Path(source).iterdir()]
    )
    names = sorted(name for name in wanted if (Path(source) / name / "SKILL.md").is_file())
    for name in names:
        shutil.copytree(Path(source) / name, target / name)
    return names


def attempt_run(case, condition, plan, skills, provider, folder, usd, slot, proof=None):
    """One agent run: prepare, let it work, record, score. Returns the score."""
    folder.mkdir(parents=True)
    with (
        taskkit.prepare(case) as (workspace, start),
        tempfile.TemporaryDirectory(prefix=f"{harness.NEUTRAL}home-") as tmp,
    ):
        home = Path(tmp).resolve()
        target = home / provider.skills_folder
        target.mkdir(parents=True)
        supplied = install_skills(skills, case.skill, plan["toolbox"], target)
        digests = {name: taskkit.folder_digest(target / name) for name in supplied}

        def prefixed(text):
            # The plain condition gets the same task. There is no skill to name.
            named = plan["invocation"] == "direct" and case.skill in supplied
            return f"{provider.prefix}{case.skill} {text}" if named else text

        request = prefixed(case.prompt())
        shared = {"model": plan["model"], "effort": plan["effort"], "proof": proof, "needs": case.needs}
        seconds, stages = plan["limits"]["seconds"], None
        if case.conduct:
            launch = handoff.Launcher(provider, shared, home, seconds, usd, folder)
            try:
                outcome, stages = case.conduct(launch, workspace, condition)
            finally:
                launch.close()
        else:
            outcome = provider.act(
                request,
                workspace.root,
                home,
                timeout=seconds,
                budget=usd,
                keep=folder / "transcript.jsonl",
                # Continuing a helper needs a saved session, which lives and ends with this run's own home.
                lasting="helpers" in case.needs,
                observe=handoff.watch_refs(workspace.project) if "helpers" in case.needs else None,
                **shared,
            )
        run = {
            "source": plan["source"],
            "experiment": plan["experiment"],
            "slot": slot,
            "condition": condition,
            "provider": plan["provider"],
            "client_version": plan["client_version"],
            "requested_model": plan["model"],
            "model": outcome.model,  # What the client said it used, or None when it doesn't say.
            "effort": plan["effort"],
            "invocation": plan["invocation"],
            # A conducted case sends each stage a request of its own.
            "request": None if case.conduct else hashlib.sha256(request.encode()).hexdigest(),
            "status": outcome.status,
            "error": outcome.error,
            "error_kind": outcome.error_kind,
            "seconds": outcome.seconds,
            "usage": outcome.usage,
            "unsupported_events": outcome.unsupported,
            "events_complete": outcome.complete,
            "gaps": list(outcome.gaps),
            "skills": {
                **skill_use(case, supplied, outcome),
                "observed": usage.observe(outcome) if provider.observes_first_skill and not case.conduct else None,
                "digests": digests,
            },
            **({"stages": stages} if stages is not None else {}),
            "events": outcome.events,
        }
        try:
            artifact = taskkit.collect(case, workspace, start, run, literals=provider.secrets())
        except (OSError, sandbox.IsolationError) as error:
            # The run is paid for and can't be scored. The others can still go on.
            kept = {"digests": {}, "run": {**taskkit.redact(run, provider.secrets()), "events": None}}
            score = taskkit.result_of(case, kept, "error", {}, {}, f"recording the work failed: {error}")
            write_json(folder / "score.json", score)
            return score
    write_json(folder / "artifact.json", artifact)
    try:
        score = taskkit.score(case, artifact)
    except (taskkit.FixtureError, taskkit.ArtifactError, sandbox.IsolationError) as error:
        score = taskkit.result_of(case, artifact, "error", {}, {}, f"scoring failed: {error}")
    write_json(folder / "score.json", score)
    return score


def skill_use(case, supplied, outcome):
    """What was installed, what the client listed, and what it was seen to load. None means unknown."""
    listed = usage.ours(outcome.listed)
    seen = listed | usage.ours(outcome.skills)
    known = outcome.listed is not None
    return {
        "supplied": supplied,
        "listed": sorted(listed) if known else None,
        "loaded": outcome.skills,
        "unexpected": sorted(
            (seen - set(supplied)) | (set(outcome.skills or []) - set(conditions.required(case.skill)))
        )
        if known or outcome.skills is not None
        else None,
    }


def print_plan(plan, order, done):
    limits, names = plan["limits"], plan["order"]
    left = min(len(order) - done, limits["runs"])
    print(
        f"{len(plan['cases'])} cases x {len(names)} conditions x {plan['repeat']} = {len(order)} runs, {done} finished"
    )
    print(
        f"Provider: {plan['provider']} {plan['client_version'] or '(not installed)'}, model {plan['model'] or 'default'}"
    )
    for name in names:
        condition = plan["conditions"][name]
        where = f" at {condition['revision'][:12]}" if condition["revision"] else ""
        print(f"  {name}{where}: {len(condition['skills'])} skills. {condition['why']}".rstrip())
    print(f"Baseline: {plan['baseline']}. Candidate: {plan['candidate']}.")
    asks = {
        "direct": "direct: the request starts with the skill's name where the skill is supplied",
        "auto": "auto: the request names no skill, and every condition gets the same words",
    }
    print(f"Invocation: {asks[plan['invocation']]}")
    full = plan["toolbox"] == "full"
    print(
        f"Toolbox: {'full: every skill of a condition' if full else 'required: the case skill and what it depends on'}"
    )
    if len(names) == 2:
        first, second = (plan["conditions"][name]["skills"] for name in names)
        differ = sorted(name for name in {*first, *second} if first.get(name) != second.get(name))
        print(f"The two differ in: {', '.join(differ) or 'nothing'}")
        same = sorted({case["skill"] for case in plan["cases"].values() if case["skill"]} - set(differ))
        if same and not any(plan["conditions"][name].get("handoff") for name in names):
            print(f"  Note: {', '.join(same)} is the same in both, so its cases can't show an effect of its text.")
    pairs = len(plan["cases"]) * plan["repeat"]
    if len(names) > 1 and pairs < plan["thresholds"]["pairs"]:
        print(
            f"  Note: {pairs} pair{'s' * (pairs > 1)} can't change a default, which takes {plan['thresholds']['pairs']}."
        )
    minutes = math.ceil(left * limits["seconds"] / 60)
    print(
        f"At most {limits['runs']} attempts in total, {limits['seconds']} s each, so up to {minutes} minutes one at a time"
    )
    print(
        f"Spending limit: {limits['usd'] and '${:g}'.format(limits['usd']) or 'none, so the cost is unknown in advance'}"
    )
    print(f"Order seed {plan['seed']}. Decision rule {plan['decision_version']}: {json.dumps(plan['thresholds'])}")


def fill(args):
    """What `run` uses for each option that wasn't given. A preset's fixed options can't be given another value."""
    preset = PRESETS.get(args.preset, {"fixed": {}, "defaults": {}})
    for name, value in preset["fixed"].items():
        if getattr(args, name) not in (None, value):
            raise conditions.ConditionError(f"--preset {args.preset} sets --{name} itself. Leave one of the two out")
    for name, value in {**RUN_DEFAULTS, **preset["defaults"], **preset["fixed"]}.items():
        if getattr(args, name) is None:
            setattr(args, name, value)
    if args.preset and not args.case and not args.skill:
        args.case = [preset["case"]]


def run(args):
    fill(args)
    chosen = choose(taskkit.load_cases(), args)
    names = list(dict.fromkeys(args.condition))
    provider = providers.get(args.provider, args.stand_in, "stand-in-key" if args.stand_in else None)
    if args.max_usd and not provider.limits_spending:
        raise conditions.ConditionError(f"{args.provider} has no spending limit. Use --max-runs and --timeout instead.")
    for case in chosen:
        odd = [name for name in names if (name in conditions.HANDOFFS) != bool(case.conduct)]
        if odd:
            wanted = " and ".join(conditions.HANDOFFS) if case.conduct else "any other condition"
            raise conditions.ConditionError(f"{case.id} can't use {', '.join(odd)}. It takes {wanted}.")
    too_old = [case.id for case in chosen if case.needs_git and git_version() < case.needs_git]
    if too_old:
        raise conditions.ConditionError(
            f"{', '.join(too_old)} needs a newer Git than {'.'.join(map(str, git_version()))}"
        )
    order = schedule(chosen, names, args.repeat, args.seed)
    saved = args.out / "experiment.json" if args.out else None
    earlier = read_json(saved) if saved and saved.exists() else None
    limits = merge_limits(args, earlier, order)
    if Budget.first_share(limits) == 0:
        raise conditions.ConditionError(f"${limits['usd']:g} is too little for {limits['runs']} attempts")
    with tempfile.TemporaryDirectory(prefix="codepail-conditions-") as tmp:
        folders = {name: Path(tmp) / str(number) for number, name in enumerate(names)}
        built = {name: conditions.build(name, folder) for name, folder in folders.items()}
        for name, condition in built.items():
            missing = (
                sorted({case.skill for case in chosen if case.skill} - set(condition["skills"]))
                if name != "plain"
                else []
            )
            if missing:
                raise conditions.ConditionError(f"{name} has no skill named {', '.join(missing)}")
        plan = settings(args, chosen, built, provider.version(), limits, names, order)
        if earlier:
            check_plan(earlier)
            plan["raised_limits"] = earlier.get("raised_limits", [])
            if earlier["limits"] != limits and earlier["limits"]["seconds"] == limits["seconds"]:
                plan["raised_limits"] = [*plan["raised_limits"], {"from": earlier["limits"], "to": limits}]
                earlier = {**earlier, "limits": limits, "raised_limits": plan["raised_limits"]}
            differ = changed_settings(earlier, plan)
            if earlier["limits"]["seconds"] != limits["seconds"]:
                differ = [*(name for name in differ if name != "limits"), "timeout"]
            if differ:
                raise conditions.ConditionError(
                    f"{args.out} holds an experiment with a different {', '.join(differ)}. "
                    "Use the same arguments and files to resume it, or a new --out."
                )
        pending, held = waiting(args, order)
        print_plan(plan, order, len(order) - len(pending) - len(held))
        needs = sorted({need for case in chosen for need in case.needs})
        ready = provider.readiness(readiness.WORK, args.readiness, needs)
        if ready.problem:
            print(f"This machine can't start it: {ready.problem}")
        if held:
            were = "run was started and has" if len(held) == 1 else "runs were started and have"
            print(f"{len(held)} {were} no result. Add --retry-errors to start again, which uses more of the model.")
        if not args.live and not args.stand_in:
            print("\nNothing was started. Add --live to spend model usage on this.")
            return 0
        if not args.out:
            raise conditions.ConditionError("--out is needed to keep the results")
        if ready.problem:
            print(f"\nRefusing to start: {ready.problem}", file=sys.stderr)
            return harness.EXIT_UNFINISHED
        args.out.mkdir(parents=True, exist_ok=True)
        with only_runner(args.out):
            write_json(saved, plan)
            budget = Budget(args.out, limits)
            # Another runner may have finished some of these while this one waited to start.
            pending, _held = waiting(args, order)

            def one(item):
                case_id, condition, number = item
                name = run_id(*item)
                attempt = budget.start(name)
                if attempt is None:
                    print(f"{name}: not started. {used_up(budget)}", flush=True)
                    return
                folder = args.out / "runs" / name / f"attempt-{attempt['attempt']}"
                case = next(case for case in chosen if case.id == case_id)
                slot = records.slot(case_id, condition, number, attempt["attempt"])
                work = (case, condition, plan, folders[condition], provider, folder, attempt["usd"], slot)
                score = attempt_run(*work, proof=args.readiness)
                print(f"{name}: {score['verdict']}. {describe(score)}", flush=True)

            harness.run_pool(one, pending, args.workers)
    return report(args.out, verify=True)


def used_up(budget):
    """Which limit stopped an attempt, and how to go on."""
    limits = budget.limits
    if len(budget.used) >= limits["runs"]:
        more = f", and a higher --max-usd than {limits['usd']:g} to pay for it" if limits["usd"] else ""
        return (
            f"The limit of {limits['runs']} attempts is used up. To go on, run the same command with a higher "
            f"--max-runs than {limits['runs']}{more}"
        )
    return (
        f"All of the ${limits['usd']:g} was promised to earlier attempts. To go on, run the same command with a "
        f"higher --max-usd than {limits['usd']:g}"
    )


def changed_settings(before, now):
    now = json.loads(json.dumps(now))
    follow = {"experiment", "schedule"}  # These follow from the others.
    return sorted(key for key in {*before, *now} - follow if before.get(key) != now.get(key))


def waiting(args, order):
    """(runs to start, runs that were started and have no result).

    A run that was started may have used the model, even one that was stopped or left nothing behind.
    So it is started again only when --retry-errors asks for that. A result is never made again.
    """
    if not args.out:
        return order, []
    entries, _torn = records.journal(args.out)
    pending, held = [], []
    for item in order:
        tries, _problems = records.attempts(args.out, item, entries)
        if not tries:
            pending.append(item)
            continue
        try:
            score = records.read_score(records.attempt_folder(args.out, item, tries[-1]))
        except taskkit.ArtifactError:
            score = None  # A damaged score is no result. The report says so.
        if score is None or score["verdict"] == "error":
            (pending if args.retry_errors else held).append(item)
    return pending, held


def check_plan(plan):
    """Refuse a saved experiment that this checkout can't read, and say which one can."""
    if plan.get("schema") != taskkit.SCHEMA:
        old = taskkit.READS_SCHEMA.get(plan.get("schema")) if isinstance(plan.get("schema"), int) else None
        how = f". Resume it from its own version: git worktree add ../codepail-old {old}" if old else ""
        raise conditions.ConditionError(
            f"this experiment has schema {plan.get('schema')!r}, and this checkout writes {taskkit.SCHEMA}{how}"
        )


def git_version():
    env = sandbox.clean_env()
    text = subprocess.run(["git", "--version"], env=env, capture_output=True, text=True, check=True).stdout
    return tuple(int(part) for part in text.split()[2].split(".")[:2])


def roles(plan, baseline, candidate):
    """(baseline, candidate, doubts, as planned). An old plan never says which was which, so it has to be told."""
    names = plan.get("order") or sorted(plan["conditions"])
    doubts = []
    if not plan.get("baseline") or not plan.get("candidate"):
        if len(names) > 1 and not (baseline and candidate):
            raise conditions.ConditionError(
                "this experiment doesn't say which condition was the baseline. "
                f"Name both: --baseline and --candidate, from {', '.join(names)}"
            )
        doubts.append("the plan didn't say in advance which condition was the baseline")
    planned = plan.get("baseline"), plan.get("candidate")
    chosen = baseline or planned[0] or names[0], candidate or planned[1] or names[-1]
    for name in chosen:
        if name not in names:
            raise conditions.ConditionError(f"{name} is not in this experiment. Choose from {', '.join(names)}")
    if planned != (None, None) and chosen != planned:
        doubts.append(f"the plan compares {planned[1]} with {planned[0]}, and this is another reading of its runs")
    return (*chosen, doubts, chosen == planned)


def report(out, baseline=None, candidate=None, verify=False):
    """Compare an experiment as planned, or explore it another way without touching the planned report."""
    out = Path(out)
    plan = read_json(out / "experiment.json")
    needed = ("schema", "source", "cases", "conditions", "repeat", "provider", "client_version", "model", "invocation")
    missing = [name for name in needed if name not in plan]
    if missing:
        raise taskkit.ArtifactError(f"{out / 'experiment.json'} doesn't say its {', '.join(missing)}")
    baseline, candidate, doubts, planned = roles(plan, baseline, candidate)
    current = plan["schema"] == taskkit.SCHEMA and plan.get("decision_version") == compare.DECISION
    if not current:
        old = taskkit.READS_SCHEMA.get(plan["schema"], "the version that made it")
        doubts.append(f"it was planned under another decision rule. The one it was planned with is at {old}")
        plan = {**plan, "thresholds": {**compare.THRESHOLDS, **plan.get("thresholds", {})}}
    rows, problems = records.rows(out, plan)
    if current and plan.get("experiment") != experiment_id(plan):
        problems.append("the plan was changed after it was written")
    doubts += problems
    refused = sandbox.probe() if verify and current else None
    if refused:
        print(f"The saved scores can't be made again here: {refused}", file=sys.stderr)
    verify = verify and not refused
    found, checked = records.check(out, plan, rows, taskkit.load_cases(), verify and current)
    summary, text = compare.compare(plan, rows, baseline, candidate, out, doubts + found, checked)
    # One name for the planned comparison with checked scores. Anything else goes beside it.
    name = "report" if planned and verify and current else "report-unverified" if planned else "report-exploratory"
    if not planned:
        name += "".join(f"--{part.replace(':', '-').replace('/', '-')}" for part in (baseline, candidate))
    write_json(out / f"{name}.json", summary)
    (out / f"{name}.md").write_text(text, encoding="utf-8")
    print(f"\n{text}\nWrote {name}.md and {name}.json to {out}")
    if refused or not current or any(row["verdict"] in ("error", "missing", "interrupted") for row in rows):
        return harness.EXIT_UNFINISHED
    return 1 if verify and (found or problems) else 0


def compare_command(args):
    return report(args.path, args.baseline, args.candidate, args.verify)


def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("use a whole number above 0")
    return value


def dollars(text):
    value = float(text)
    if not 0 < value < math.inf:
        raise argparse.ArgumentTypeError("use an amount above 0")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name, function, text):
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(function=function)
        return command

    def filters(command):
        command.add_argument("--case", action="append", help="a case id, repeatable")
        command.add_argument("--skill", action="append", help=f"a skill, repeatable: {SKILL_TASKS}")
        command.add_argument("--held-out", action="store_true", help="include cases kept for a final check")

    command = add("demo", demo, "score, save and replay one scripted coverage case, offline")
    command.add_argument("--case", default=FIRST, choices=(FIRST, REPAIR), help=f"default: {FIRST}")
    command.add_argument("--out", type=Path, default=Path("evals-out/demo"))
    command = add("list", list_cases, "list the cases")
    filters(command)
    command.add_argument("--verbose", action="store_true", help="show criteria and examples")
    filters(add("examples", examples, "check that the scripted examples get their known scores, offline"))
    command = add("replay", replay, "score saved artifacts again, without a model")
    command.add_argument("path", type=Path, help="an artifact.json, or a folder that holds some")
    command = add("doctor", doctor, "show what this machine can run, without a model")
    command.add_argument("--provider", action="append", choices=sorted(providers.PROVIDERS))
    command.add_argument("--readiness", type=Path, help="what a smoke check saved")
    command = add(
        "smoke", smoke.run, "plan a small check of what only a real call can show, and start it only with --live"
    )
    command.add_argument("--provider", choices=sorted(providers.PROVIDERS), default="claude")
    command.add_argument("--model", help="a model name for that provider")
    command.add_argument("--timeout", type=positive, default=180, help="seconds per call")
    command.add_argument("--max-usd", type=dollars, help="spending limit for the whole check, claude only")
    command.add_argument(
        "--out", type=Path, help="where to save the result (default: evals-out/readiness-<client>.json)"
    )
    command.add_argument("--live", action="store_true", help="really start the client, which uses a model")
    command.add_argument("--stand-in", metavar="PATH", help="run a fake client instead, to test the check")
    command = add("run", run, "plan an experiment, and start it only with --live")
    filters(command)
    command.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        help="automatic: no skills against the whole toolbox, same request, no skill named (default case: coverage-outbox)",
    )
    command.add_argument(
        "--condition", action="append", help="plain, current, rev:<commit>, worktree or variant:<name>"
    )
    command.add_argument("--provider", choices=sorted(providers.PROVIDERS), default="claude")
    command.add_argument("--model", help="a model name for that provider")
    command.add_argument("--effort", help="an effort level for that provider")
    command.add_argument(
        "--invocation", choices=("direct", "auto"), help="name the skill (default), or let the agent find it"
    )
    command.add_argument(
        "--toolbox",
        choices=("required", "full"),
        help="the skill and what it needs (default), or every skill",
    )
    command.add_argument("--repeat", type=positive, help="runs per case and condition (default 1)")
    command.add_argument("--seed", type=int, help="seed for the order of the runs (default 1)")
    command.add_argument("--workers", type=int, choices=range(1, 5), default=1, help="runs at the same time")
    command.add_argument("--timeout", type=positive, default=1200, help="seconds per run")
    command.add_argument("--max-runs", type=positive, help="attempts in total, retries and resumes included")
    command.add_argument("--max-usd", type=dollars, help="spending limit for the experiment, claude only")
    command.add_argument("--goal", choices=("better", "cheaper"), help="what the candidate has to show")
    command.add_argument("--out", type=Path, help="folder for results. An unfinished experiment there is resumed")
    command.add_argument(
        "--retry-errors",
        action="store_true",
        help="start runs again that ended in an error, were stopped or left no result. This uses more of the model",
    )
    command.add_argument("--readiness", type=Path, help="what a smoke check saved for this client and version")
    command.add_argument("--live", action="store_true", help="really start the agent, which uses a model")
    command.add_argument("--stand-in", metavar="PATH", help="run a fake client instead, to test the harness")
    command = add("compare", compare_command, "report on an experiment")
    command.add_argument("path", type=Path)
    command.add_argument("--baseline", help="default: the first condition")
    command.add_argument("--candidate", help="default: the last condition")
    command.add_argument(
        "--verify", action="store_true", help="score the saved work again, isolated, which a recommendation needs"
    )
    args = parser.parse_args(argv)
    if getattr(args, "live", False) and args.stand_in:
        parser.error("use --live or --stand-in, not both")
    try:
        return args.function(args)
    except (conditions.ConditionError, taskkit.ArtifactError) as error:
        print(f"run_tasks.py: error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(harness.main_guard(main))
