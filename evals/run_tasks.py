#!/usr/bin/env python3
"""Give an agent small real tasks and check the files, tests and Git history it leaves behind.

Start here. It needs no account, no model and nothing installed:

    python3 evals/run_tasks.py demo

Look around, still offline:

    python3 evals/run_tasks.py list                     every case, by skill
    python3 evals/run_tasks.py examples --skill panel   score the scripted examples
    python3 evals/run_tasks.py replay evals-out/demo    score saved artifacts again
    python3 evals/run_tasks.py doctor                   what could run on this machine

Compare two versions of the skills. This prints the plan. Adding --live starts it, and that
uses a model and an API key:

    python3 evals/run_tasks.py run --skill coverage --condition current --condition worktree \\
        --provider claude --repeat 3 --out evals-out/coverage
    python3 evals/run_tasks.py compare evals-out/coverage

Exit status: 2 for bad arguments or an artifact that doesn't match this checkout, and 3 when
something could not run or finish. Otherwise demo, examples and replay give 0 when the scores
are the expected ones and 1 when one is not. run and compare give 0 once every run has a score,
even a failing one, so read the report.
"""

import argparse
import fcntl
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
import conditions
import harness
import providers
import sandbox
import taskkit
from compare import THRESHOLDS, compare

SKILL_TASKS = "coverage, panel, deliver, coordinate, prune, reconcile and do-the-things"
FIRST = "coverage-ledger"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    partial.replace(path)


def read_json(path):
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise taskkit.ArtifactError(f"can't read {path}: {error}") from None
    if not isinstance(found, dict):
        raise taskkit.ArtifactError(f"{path} holds no JSON object")
    return found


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
        print(f"{case.id}  ({case.skill}){label}\n  {case.title}")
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
    """Score saved artifacts again. The saved score is compared, never trusted."""
    cases, status = taskkit.load_cases(), 0
    for path in find_artifacts(args.path):
        try:
            artifact = read_json(path)
            case = cases.get(str(artifact.get("case")))
            if not case:
                raise taskkit.ArtifactError("it names no case in this checkout")
            score = taskkit.rescore(case, artifact)
            saved = path.with_name("score.json")
            before = read_json(saved).get("verdict") if saved.is_file() else None
        except (taskkit.ArtifactError, taskkit.FixtureError, sandbox.IsolationError) as error:
            print(f"REFUSED {path}: {error}")
            status = max(status, 2 if isinstance(error, taskkit.ArtifactError) else 3)
            continue
        same = before in (None, score["verdict"])
        if not same:
            status = max(status, 1)
        note = "" if same else f" (the saved score says {before})"
        print(f"{'replayed' if same else 'CHANGED '} {path}: {score['verdict']}{note}. {describe(score)}")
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
        blocked = provider.problem()
        print(f"  Executable tasks: {'refused. ' + blocked if blocked else 'ready'}")
        if version and not problem:
            print(f"  Client inside the outer sandbox: {confined_version(provider)}")
            print(f"  Its own tool sandbox: {provider.tool_check()}")
        reason = providers.trigger_support(name)
        print(f"  Trigger evals: {'not supported. ' + reason if reason else 'supported'}")
    return 0


def confined_version(provider):
    with tempfile.TemporaryDirectory(prefix="codepail-doctor-") as tmp:
        workspace, home = Path(tmp).resolve() / "workspace", Path(tmp).resolve() / "home"
        (workspace / "project").mkdir(parents=True)
        home.mkdir()
        provider.secret = provider.secret or "dummy"
        line, env = provider.confine(["--version"], workspace, home)
        done = sandbox.execute(line, None, env, 60)
        if done.timed_out:
            return "doesn't answer --version within a minute"
        return "starts" if done.code == 0 else f"doesn't start: {done.err.strip()[-200:]}"


# Live experiments


def settings(args, chosen, built, provider, version, limits):
    """Everything that defines an experiment. A resumed run has to match all of it."""
    return {
        "schema": taskkit.SCHEMA,
        "source": "stand-in" if args.stand_in else "live",
        "provider": args.provider,
        "client_version": version,
        "model": args.model,
        "effort": args.effort,
        "invocation": args.invocation,
        "toolbox": args.toolbox,
        "conditions": built,
        "cases": {
            case.id: {
                "skill": case.skill,
                "split": case.split,
                "case": taskkit.folder_digest(taskkit.TASKS / case.family),
            }
            for case in chosen
        },
        "scorer": taskkit.scorer_digest(),
        "repeat": args.repeat,
        "seed": args.seed,
        "limits": limits,
        "raised_limits": [],
        "thresholds": {**THRESHOLDS, **({"goal": args.goal} if args.goal else {})},
    }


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


def run_id(case, condition, number):
    return f"{case}--{condition.replace(':', '-').replace('/', '-')}--{number}"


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
            attempt = {"run": name, "attempt": sum(item["run"] == name for item in self.used) + 1, "usd": share}
            torn = self.path.exists() and self.path.read_bytes()[-1:] not in (b"", b"\n")
            with self.path.open("a", encoding="utf-8") as file:
                file.write("\n" if torn else "")
                file.write(json.dumps({**attempt, "started": int(time.time())}) + "\n")
            self.used.append(attempt)
            return attempt

    def entry(self, line):
        try:
            return json.loads(line)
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
    """Copy a condition's skills into a fresh home folder and return their names."""
    import shutil

    wanted = conditions.required(skill) if toolbox == "required" else [path.name for path in Path(source).iterdir()]
    names = sorted(name for name in wanted if (Path(source) / name / "SKILL.md").is_file())
    for name in names:
        shutil.copytree(Path(source) / name, target / name)
    return names


def attempt_run(case, condition, plan, skills, provider, folder, usd):
    """One agent run: prepare, let it work, record, score. Returns the score."""
    folder.mkdir(parents=True)
    with taskkit.prepare(case) as (workspace, start), tempfile.TemporaryDirectory(prefix="codepail-home-") as tmp:
        home = Path(tmp).resolve()
        target = home / provider.skills_folder
        target.mkdir(parents=True)
        supplied = install_skills(skills, case.skill, plan["toolbox"], target)
        prompt = case.prompt()
        # The plain condition gets the same task. There is no skill to name.
        if plan["invocation"] == "direct" and case.skill in supplied:
            prompt = f"{provider.prefix}{case.skill} {prompt}"
        outcome = provider.act(
            prompt,
            workspace.root,
            home,
            model=plan["model"],
            effort=plan["effort"],
            timeout=plan["limits"]["seconds"],
            budget=usd,
            keep=folder / "transcript.jsonl",
        )
        run = {
            "source": plan["source"],
            "condition": condition,
            "provider": plan["provider"],
            "client_version": plan["client_version"],
            "model": outcome.model or plan["model"],
            "effort": plan["effort"],
            "invocation": plan["invocation"],
            "status": outcome.status,
            "error": outcome.error,
            "error_kind": outcome.error_kind,
            "seconds": outcome.seconds,
            "usage": outcome.usage,
            "unsupported_events": outcome.unsupported,
            "skills": skill_use(case, plan, supplied, outcome),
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


def skill_use(case, plan, supplied, outcome):
    """What was installed, what the client listed, and what it was seen to load. None means unknown."""
    ours = set(harness.SKILL_NAMES)
    seen = {name for name in [*(outcome.listed or []), *(outcome.skills or [])] if name in ours}
    known = outcome.listed is not None
    return {
        "supplied": supplied,
        "listed": sorted(ours & set(outcome.listed)) if known else None,
        "loaded": outcome.skills,
        "unexpected": sorted(
            (seen - set(supplied)) | (set(outcome.skills or []) - set(conditions.required(case.skill)))
        )
        if known or outcome.skills is not None
        else None,
    }


def print_plan(plan, order, done):
    limits, names = plan["limits"], list(plan["conditions"])
    left = min(len(order) - done, limits["runs"])
    print(
        f"{len(plan['cases'])} cases x {len(names)} conditions x {plan['repeat']} = {len(order)} runs, {done} finished"
    )
    print(
        f"Provider: {plan['provider']} {plan['client_version'] or '(not installed)'}, model {plan['model'] or 'default'}"
    )
    for name, condition in plan["conditions"].items():
        where = f" at {condition['revision'][:12]}" if condition["revision"] else ""
        print(f"  {name}{where}: {len(condition['skills'])} skills. {condition['why']}".rstrip())
    if len(names) == 2:
        first, second = (plan["conditions"][name]["skills"] for name in names)
        differ = sorted(name for name in {*first, *second} if first.get(name) != second.get(name))
        print(f"The two differ in: {', '.join(differ) or 'nothing'}")
        same = sorted({case["skill"] for case in plan["cases"].values()} - set(differ))
        if same:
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
    print(f"Order seed {plan['seed']}. Decision rule: {json.dumps(plan['thresholds'])}")


def run(args):
    chosen = choose(taskkit.load_cases(), args)
    names = list(dict.fromkeys(args.condition or ["current", "worktree"]))
    provider = providers.get(args.provider, args.stand_in, "stand-in-key" if args.stand_in else None)
    if args.max_usd and not provider.limits_spending:
        raise conditions.ConditionError(f"{args.provider} has no spending limit. Use --max-runs and --timeout instead.")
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
            missing = sorted({case.skill for case in chosen} - set(condition["skills"])) if name != "plain" else []
            if missing:
                raise conditions.ConditionError(f"{name} has no skill named {', '.join(missing)}")
        plan = settings(args, chosen, built, provider, provider.version(), limits)
        if earlier:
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
        pending = [item for item in order if wants_run(args, item)]
        print_plan(plan, order, len(order) - len(pending))
        if not args.live and not args.stand_in:
            print("\nNothing was started. Add --live to spend model usage on this.")
            return 0
        if not args.out:
            raise conditions.ConditionError("--out is needed to keep the results")
        reason = provider.problem()
        if reason:
            print(f"\nRefusing to start: {reason}", file=sys.stderr)
            return harness.EXIT_UNFINISHED
        args.out.mkdir(parents=True, exist_ok=True)
        with only_runner(args.out):
            write_json(saved, plan)
            budget = Budget(args.out, limits)
            # Another runner may have finished some of these while this one waited to start.
            pending = [item for item in order if wants_run(args, item)]

            def one(item):
                case_id, condition, _number = item
                name = run_id(*item)
                attempt = budget.start(name)
                if attempt is None:
                    print(f"{name}: not started. {used_up(budget)}", flush=True)
                    return
                folder = args.out / "runs" / name / f"attempt-{attempt['attempt']}"
                case = next(case for case in chosen if case.id == case_id)
                score = attempt_run(case, condition, plan, folders[condition], provider, folder, attempt["usd"])
                print(f"{name}: {score['verdict']}. {describe(score)}", flush=True)

            harness.run_pool(one, pending, args.workers)
    return report(args.out, args)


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
    return sorted(key for key in {*before, *now} if before.get(key) != now.get(key))


def last_attempt(out, item):
    folders = (out / "runs" / run_id(*item)).glob("attempt-*")
    return max(folders, key=lambda path: int(path.name.split("-")[1]), default=None)


def wants_run(args, item):
    """Whether a run still has to happen: it has no score yet, was interrupted, or ended in an error and may be retried."""
    last = last_attempt(args.out, item) if args.out else None
    if last is None:
        return True
    if not (last / "score.json").exists():
        return True
    score = read_json(last / "score.json")
    # Ctrl-C is no result. The attempt still counts toward the limits.
    stopped = score["run"].get("error_kind") == "cancelled"
    return score["verdict"] == "error" and (args.retry_errors or stopped)


def git_version():
    text = subprocess.run(["git", "--version"], capture_output=True, text=True, check=True).stdout
    return tuple(int(part) for part in text.split()[2].split(".")[:2])


def report(out, args):
    plan = read_json(Path(out) / "experiment.json")
    names = list(plan["conditions"])
    baseline = getattr(args, "baseline", None) or names[0]
    candidate = getattr(args, "candidate", None) or names[-1]
    for name in (baseline, candidate):
        if name not in names:
            raise conditions.ConditionError(f"{name} is not in this experiment. Choose from {', '.join(names)}")
    rows = []
    for case in plan["cases"]:
        for name in names:
            for number in range(1, plan["repeat"] + 1):
                folder = last_attempt(Path(out), [case, name, number])
                tries = len(list((Path(out) / "runs" / run_id(case, name, number)).glob("attempt-*")))
                path = folder / "score.json" if folder else None
                score = read_json(path) if path and path.exists() else None
                state = "missing" if folder is None else "interrupted"
                rows.append(
                    {
                        "case": case,
                        "condition": name,
                        "repetition": number,
                        "attempts": tries,
                        "verdict": score["verdict"] if score else state,
                        "path": folder.relative_to(out).as_posix() if folder else None,
                        "score": score,
                    }
                )
    summary, text = compare(plan, rows, baseline, candidate, out)
    write_json(Path(out) / "report.json", summary)
    (Path(out) / "report.md").write_text(text, encoding="utf-8")
    print(f"\n{text}\nWrote report.md and report.json to {out}")
    if any(row["verdict"] in ("error", "missing", "interrupted") for row in rows):
        return harness.EXIT_UNFINISHED
    return 0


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
    command.add_argument("--out", type=Path, default=Path("evals-out/demo"))
    command = add("list", list_cases, "list the cases")
    filters(command)
    command.add_argument("--verbose", action="store_true", help="show criteria and examples")
    filters(add("examples", examples, "check that the scripted examples get their known scores, offline"))
    command = add("replay", replay, "score saved artifacts again, without a model")
    command.add_argument("path", type=Path, help="an artifact.json, or a folder that holds some")
    command = add("doctor", doctor, "show what this machine can run, without a model")
    command.add_argument("--provider", action="append", choices=sorted(providers.PROVIDERS))
    command = add("run", run, "plan an experiment, and start it only with --live")
    filters(command)
    command.add_argument(
        "--condition", action="append", help="plain, current, rev:<commit>, worktree or variant:<name>"
    )
    command.add_argument("--provider", choices=sorted(providers.PROVIDERS), default="claude")
    command.add_argument("--model", help="a model name for that provider")
    command.add_argument("--effort", help="an effort level for that provider")
    command.add_argument(
        "--invocation", choices=("direct", "auto"), default="direct", help="name the skill, or let the agent find it"
    )
    command.add_argument(
        "--toolbox",
        choices=("required", "full"),
        default="required",
        help="the skill and what it needs, or every skill",
    )
    command.add_argument("--repeat", type=positive, default=1, help="runs per case and condition")
    command.add_argument("--seed", type=int, default=1, help="seed for the order of the runs")
    command.add_argument("--workers", type=int, choices=range(1, 5), default=1, help="runs at the same time")
    command.add_argument("--timeout", type=positive, default=1200, help="seconds per run")
    command.add_argument("--max-runs", type=positive, help="attempts in total, retries and resumes included")
    command.add_argument("--max-usd", type=dollars, help="spending limit for the experiment, claude only")
    command.add_argument("--goal", choices=("better", "cheaper"), help="what the candidate has to show")
    command.add_argument("--out", type=Path, help="folder for results. An unfinished experiment there is resumed")
    command.add_argument("--retry-errors", action="store_true", help="try runs that ended in an error again")
    command.add_argument("--live", action="store_true", help="really start the agent, which uses a model")
    command.add_argument("--stand-in", metavar="PATH", help="run a fake client instead, to test the harness")
    command = add("compare", lambda args: report(args.path, args), "report on an experiment")
    command.add_argument("path", type=Path)
    command.add_argument("--baseline", help="default: the first condition")
    command.add_argument("--candidate", help="default: the last condition")
    args = parser.parse_args(argv)
    if args.command == "run" and args.live and args.stand_in:
        parser.error("use --live or --stand-in, not both")
    try:
        return args.function(args)
    except (conditions.ConditionError, taskkit.ArtifactError) as error:
        print(f"run_tasks.py: error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(harness.main_guard(main))
