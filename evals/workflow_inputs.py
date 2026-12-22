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

SUITES = ("triggers", "scenarios", "both", "quality")
# With baselines and grading, more cases than this could outlast the job. Batches get smaller, never cut short.
MAX_CASES = 30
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
    }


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
    if given["cross_skill"] and suite != "scenarios":
        raise InputError("Cross-skill cases are scenarios. Choose the scenarios suite")
    if given["cross_skill"] and given["skill"]:
        raise InputError("Choose a skill or the cross-skill cases, not both")
    found = {}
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


def check(env):
    given = read(env)
    try:
        commands(given)
    except InputError as error:
        fail(error)
        return 2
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
        script = Path(__file__).with_name(command[0])
        only = environment.runner(keys_for(name, given), env)
        code = subprocess.run([sys.executable, str(script), *command[1:]], env=only, check=False).returncode
        if code:
            fail(EXITS.get(code, f"The {{}} eval runner stopped with exit code {code}.").format(name))
        # Keep the worst code across both suites. 3 says nothing about the skills, so it outranks 1.
        worst = max(worst, code if code > 0 else 1) if code else worst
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
