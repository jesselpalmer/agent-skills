#!/usr/bin/env python3
"""Check the Skill evals workflow's inputs, then run the suites they ask for.

The workflow passes its inputs as environment variables, so nothing typed into a form becomes
shell code. `check` runs before any client is installed and sees only whether a key exists.
`run` gets the keys of the chosen providers.

    SUITE=scenarios CROSS_SKILL=true BATCH=1/2 HAS_CLAUDE_KEY=true python3 evals/workflow_inputs.py check
"""

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import environment
import harness
import providers
import run_tasks
import taskkit

SUITES = ("triggers", "scenarios", "both", "quality", "smoke", "tasks")
# Suites with a spending limit, and the limit in dollars when none is given.
LIMITS = {"smoke": 4, "tasks": 30}
LARGEST_LIMIT = 100
# What a tasks run sets aside of its limit for the smoke check that comes first.
SMOKE_SHARE = 4
# Each attempt gets an equal part of the rest. With less than this it would likely be cut short, which shows nothing.
ATTEMPT_SHARE = 3
READINESS = "evals-out/readiness-claude.json"
TASKS_OUT = "evals-out/tasks"
# Attempts take up to 20 minutes each, one at a time, and the job stops after 350 minutes.
MAX_ATTEMPTS = 16
# With baselines and grading, more cases than this could outlast the job. Batches get smaller, never cut short.
MAX_CASES = 30
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MODEL = re.compile(r"[A-Za-z0-9][\w.:/\[\]-]{0,99}")
EXITS = {
    1: "Some {} evals failed. See the log for which.",
    2: "The {} eval runner rejected its arguments. Check the inputs.",
    3: "Some {} eval runs could not finish. See the log for each run's error.",
}


class InputError(ValueError):
    pass


def read(env):
    """The workflow's inputs, with blanks replaced by their defaults."""

    def value(name, default=""):
        return env.get(name, "").strip() or default

    provider = value("PROVIDER", "claude")
    return {
        "suite": value("SUITE", "triggers"),
        "skill": value("SKILL"),
        "cross_skill": value("CROSS_SKILL", "false") == "true",
        "batch": value("BATCH", "1/1"),
        "provider": provider,
        "model": value("MODEL"),
        "grader_provider": value("GRADER_PROVIDER", provider),
        "grader_model": value("GRADER_MODEL"),
        "runs": value("RUNS", "3"),
        "case": value("CASE"),
        "baseline": value("BASELINE", "plain"),
        "candidate": value("CANDIDATE", "worktree"),
        "repeat": value("REPEAT", "1"),
        "max_usd": value("MAX_USD"),
        "automatic": value("AUTOMATIC", "false") == "true",
        "effort": value("EFFORT"),
    }


def spending(given):
    """The run's limit in dollars. Raises InputError when the suite can't keep one."""
    suite, text = given["suite"], given["max_usd"]
    if given["provider"] != "claude":
        raise InputError(f"The {suite} suite runs with claude only here, because codex has no spending limit")
    if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", text or str(LIMITS[suite])):
        raise InputError(f"{text!r} is not a number of dollars, such as {LIMITS[suite]}")
    limit = float(text or LIMITS[suite])
    if not 0 < limit <= LARGEST_LIMIT:
        raise InputError(f"Use a spending limit above $0 and up to ${LARGEST_LIMIT}")
    if suite == "tasks" and limit <= SMOKE_SHARE:
        raise InputError(f"Use more than ${SMOKE_SHARE}, which the smoke check before the tasks may use")
    return limit


def smoke_command(limit):
    return ["run_tasks.py", "smoke", "--provider", "claude", "--max-usd", f"{limit:g}", "--out", READINESS, "--live"]


def task_command(given, limit):
    """The run_tasks.py command for one comparison, which refuses to start without the smoke check's result."""
    if given["automatic"]:
        if (given["baseline"], given["candidate"]) != ("plain", "worktree"):
            raise InputError("Automatic compares plain with worktree. Leave the baseline and candidate as they are")
        if not given["case"] and not given["skill"]:
            given = {**given, "case": run_tasks.PRESETS["automatic"]["case"]}
    if not given["case"] and not given["skill"]:
        raise InputError("Choose a case or a skill to run the tasks. `run_tasks.py list` shows both")
    if not re.fullmatch(r"[1-9]\d?", given["repeat"]):
        raise InputError("Use a whole number from 1 for the pairs per case")
    if given["baseline"] == given["candidate"]:
        raise InputError("Choose two different conditions to compare")
    cases = [
        case
        for case in taskkit.load_cases().values()
        if given["skill"] in ("", case.skill)
        and (case.id == given["case"] if given["case"] else case.split != "held-out")
    ]
    if not cases:
        raise InputError("No task case matches. `run_tasks.py list` shows them")
    attempts = len(cases) * 2 * int(given["repeat"])
    if attempts > MAX_ATTEMPTS:
        raise InputError(f"That is {attempts} attempts, and a job has time for {MAX_ATTEMPTS}. Choose fewer")
    if limit < attempts * ATTEMPT_SHARE:
        least = SMOKE_SHARE + attempts * ATTEMPT_SHARE
        raise InputError(f"{attempts} attempts need a limit of at least ${least}, or they could be cut short")
    command = ["run_tasks.py", "run", "--provider", "claude"]
    for flag, name in (("--case", "case"), ("--skill", "skill")):
        command += [f"{flag}={given[name]}"] if given[name] else []
    arms = [f"--condition={given[name]}" for name in ("baseline", "candidate")]
    command += ["--preset", "automatic"] if given["automatic"] else arms
    command += ["--effort", given["effort"]] if given["effort"] else []
    command += ["--repeat", given["repeat"], "--max-usd", f"{limit:g}"]
    return [*command, "--readiness", READINESS, "--out", TASKS_OUT, "--live"]


def commands(given):
    """The runner commands for valid inputs, by suite. Raises InputError with what to change."""
    suite, provider = given["suite"], given["provider"]
    if suite not in SUITES:
        raise InputError(f"Choose a suite from {', '.join(SUITES)}")
    for name in (provider, given["grader_provider"]):
        if name not in providers.PROVIDERS:
            raise InputError(f"Choose a provider from {', '.join(sorted(providers.PROVIDERS))}")
    if given["skill"] and given["skill"] not in harness.SKILL_NAMES:
        raise InputError(f"No skill named {given['skill']!r}")
    for name in ("model", "grader_model"):
        if given[name] and not MODEL.fullmatch(given[name]):
            raise InputError(f"{given[name]!r} is not a model name")
    if not (given["runs"].isdigit() and 1 <= int(given["runs"]) <= 10):
        raise InputError("Use 1 to 10 runs per trigger query")
    if given["effort"] and (suite != "tasks" or given["effort"] not in EFFORTS):
        raise InputError(f"The effort is for the tasks suite, and one of {', '.join(EFFORTS)}")
    if given["automatic"] and suite != "tasks":
        raise InputError("Automatic is a way to run the tasks. Choose the tasks suite")
    if given["cross_skill"] and suite != "scenarios":
        raise InputError("Cross-skill cases are scenarios. Choose the scenarios suite")
    if given["cross_skill"] and given["skill"]:
        raise InputError("Choose a skill or the cross-skill cases, not both")
    found = {}
    if suite in LIMITS:
        limit = spending(given)
        if suite == "smoke":
            found["smoke"] = smoke_command(limit)
        else:
            found["task"] = task_command(given, round(limit - SMOKE_SHARE, 2))
            # The proof counts only for this machine's client and settings, so every job makes its own.
            found = {"smoke": smoke_command(SMOKE_SHARE), **found}
        for command in found.values():
            command += ["--model", given["model"]] if given["model"] else []
        return found
    if given["max_usd"]:
        raise InputError(f"The {suite} suite has no spending limit. Leave it blank")
    if suite == "quality":
        if provider != "claude":
            raise InputError("The quality suite's judge runs on Claude")
        return found
    if suite in ("triggers", "both"):
        reason = providers.trigger_support(provider)
        if reason:
            raise InputError(reason)
        found["trigger"] = ["run_triggers.py", "--runs", given["runs"], "--out", "evals-out/triggers.json"]
    if suite in ("scenarios", "both"):
        if not given["skill"] and not given["cross_skill"]:
            raise InputError("Choose a skill or the cross-skill cases to run the scenario evals")
        match = re.fullmatch(r"([1-9]\d?)/([1-9]\d?)", given["batch"])
        if not match or int(match[1]) > int(match[2]):
            raise InputError(f"{given['batch']!r} is not a batch such as 1/2")
        number, count = int(match[1]), int(match[2])
        pairs = [pair for pair in harness.all_scenarios() if pair[1]["skill"] == (given["skill"] or None)]
        largest = len(harness.take_batch(pairs, 1, count))
        if largest > MAX_CASES:
            needed = -(-len(pairs) // MAX_CASES)
            raise InputError(f"{len(pairs)} cases need at least {needed} batches, such as 1/{needed}")
        if not harness.take_batch(pairs, number, count):
            raise InputError(f"There are only {len(pairs)} cases, so batch {given['batch']} is empty")
        found["scenario"] = ["run_scenarios.py", "--batch", given["batch"], "--out", "evals-out/scenarios"]
        found["scenario"] += ["--grader-provider", given["grader_provider"]]
        found["scenario"] += ["--grader-model", given["grader_model"]] if given["grader_model"] else []
        found["scenario"] += ["--cross-skill"] if given["cross_skill"] else []
    for command in found.values():
        command += ["--provider", provider]
        command += ["--skill", given["skill"]] if given["skill"] else []
        command += ["--model", given["model"]] if given["model"] else []
    return found


def needed_keys(given):
    """The providers this selection signs in to."""
    if given["suite"] in ("scenarios", "both"):
        return sorted({given["provider"], given["grader_provider"]})
    return [given["provider"]]


def keys_for(name, given):
    """The providers one runner signs in to. Triggers never grade, so they never need the grader's key."""
    return sorted({given["provider"], given["grader_provider"]}) if name == "scenario" else [given["provider"]]


def fail(message):
    print(f"::error::{message}")


def start(command, env):
    script = Path(__file__).with_name(command[0])
    return subprocess.run([sys.executable, str(script), *command[1:]], env=env, check=False).returncode


def summarize(env):
    """Put what a smoke check or a comparison found on the run's page."""
    if not env.get("GITHUB_STEP_SUMMARY"):
        return
    parts = []
    proof, report = harness.ROOT / READINESS, harness.ROOT / TASKS_OUT / "report.md"
    if proof.is_file():
        parts.append(f"## Smoke check\n\n```json\n{proof.read_text(encoding='utf-8').strip()}\n```\n")
    if report.is_file():
        parts.append(report.read_text(encoding="utf-8"))
    with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as file:
        file.write("\n".join(parts))


def check(env):
    given = read(env)
    try:
        found = commands(given)
    except InputError as error:
        fail(error)
        return 2
    if "task" in found:
        # The runner's own plan, without a key or a model, so a bad case or condition fails before anything is spent.
        planned = [part for part in found["task"] if part != "--live"]
        code = start(planned, environment.runner((), env))
        if code:
            fail("The task runner rejected this selection. See the log")
            return code
    status = 0
    for name in needed_keys(given):
        if env.get(f"HAS_{name.upper()}_KEY") != "true":
            fail(f"Add the {providers.PROVIDERS[name].key} repository secret to run these evals with {name}")
            status = 1
    if not status and env.get("GITHUB_OUTPUT"):
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            for name in providers.PROVIDERS:
                file.write(f"{name}={'true' if name in needed_keys(given) else 'false'}\n")
    return status


def run(env):
    try:
        given = read(env)
        found = commands(given)
    except InputError as error:
        fail(error)
        return 2
    worst = 0
    for name, command in found.items():
        code = start(command, environment.runner(keys_for(name, given), env))
        if code:
            fail(EXITS.get(code, f"The {{}} eval runner stopped with exit code {code}.").format(name))
        # Keep the worst code across both suites. 3 says nothing about the skills, so it outranks 1.
        worst = max(worst, code if code > 0 else 1) if code else worst
    if given["suite"] in LIMITS:
        summarize(env)
    return worst


def main(argv=None):
    action = (sys.argv[1:] if argv is None else argv)[:1]
    if action == ["check"]:
        return check(dict(os.environ))
    if action == ["run"]:
        return run(dict(os.environ))
    print(__doc__)
    return 0 if action in (["-h"], ["--help"]) else 2


if __name__ == "__main__":
    sys.exit(main())
