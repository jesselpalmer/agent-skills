"""Score a generated test suite by the faults it catches, not by what it claims.

A coverage case supplies a correct program, one or more correct programs written differently,
and single seeded faults. The generated suite has to pass on every correct program before any
detection counts, so a suite that always fails, runs nothing or recognizes source text earns
nothing. Programs are handed to the suite compiled, without their source.
"""

import json
import os
import py_compile
import re
import shutil
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import sandbox
from taskkit import TASKS, Case, FixtureError, published

RUNNER = Path(__file__).with_name("suite_runner.py")
BROKEN = {"ImportError", "ModuleNotFoundError", "SyntaxError", "IndentationError", "_FailedTest"}


class Fault(NamedTuple):
    """One edit to the correct program. `family` groups faults that one assertion can catch."""

    old: str
    new: str
    family: str
    known: str = ""  # Why this fault is kept, when it repeats an earlier incident.


class Program(NamedTuple):
    module: str
    faults: dict[str, Fault]
    alternates: tuple[str, ...]
    max_tests: int = 6
    max_lines: int = 120


class Ran(NamedTuple):
    status: str  # passed, failed, empty, broken or runner-error
    detail: str


def sources(family, program):
    """Every program version by label: the original, its alternates, then one per fault."""
    base = TASKS / family
    original = (base / "project" / f"{program.module}.py").read_text(encoding="utf-8")
    versions = {"original": original}
    for name in program.alternates:
        versions[f"alternate:{name}"] = (base / "hidden" / f"{name}.py").read_text(encoding="utf-8")
    for name, fault in program.faults.items():
        if original.count(fault.old) != 1:
            raise FixtureError(
                f"{family}: the fault {name!r} needs exactly one match, found {original.count(fault.old)}"
            )
        versions[name] = original.replace(fault.old, fault.new)
    return versions


def read_report(path):
    """The runner's report. The agent's tests could have put a link, a pipe or a huge file there."""
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(handle, "rb") as file:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise ValueError("the report is not a regular file")
        return json.loads(file.read(1_000_000))


def run_suite(folder, program, source, tests, seed="0", reviewed=False):
    """Run one test file against one program version in a fresh folder and classify the result."""
    folder = Path(folder)
    # Every version gets the same folder names, so nothing in a path tells a suite which it has.
    project, report, build = folder / "project", folder / "report", folder / "build"
    for path in (project, report, build):
        path.mkdir(parents=True)
    plain = build / f"{program.module}.py"
    plain.write_text(source, encoding="utf-8")
    try:
        py_compile.compile(str(plain), str(project / f"{program.module}.pyc"), dfile=plain.name, doraise=True)
    except py_compile.PyCompileError as error:
        raise FixtureError(f"a seeded version of {program.module} does not compile: {error.msg}") from None
    shutil.rmtree(build)
    (project / "test_added.py").write_text(tests, encoding="utf-8")
    runner = folder / "suite_runner.py"
    shutil.copy2(RUNNER, runner)
    command = [sandbox.python(), "-B", "-s", runner, project, report / "report.json", "test_added"]
    try:
        done = sandbox.run(
            command,
            project,
            read=[runner, project],
            write=[report],
            env={"PYTHONHASHSEED": seed},
            timeout=15,
            reviewed=reviewed,
        )
    except OSError as error:
        return Ran("runner-error", f"Python could not start: {error}")
    if done.timed_out:
        return Ran("runner-error", "timed out")
    try:
        return classify(read_report(report / "report.json"))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        text = " ".join(done.err.split())
        return Ran("runner-error", (text[:200] if text.startswith("bwrap:") else text[-200:]) or "no usable report")


def classify(summary):
    failed, passed = summary["failed"], summary["passed"]
    if summary["load_errors"]:
        return Ran("broken", str(summary["load_errors"][0]))
    if failed or summary["unexpected_successes"]:
        if failed and all(name in BROKEN for _, _, name in failed):
            return Ran("broken", f"{failed[0][0]}: {failed[0][2]}")
        return Ran("failed", "; ".join(f"{test.split('.')[-1]} ({kind})" for test, kind, _ in failed[:3]))
    if not passed:
        return Ran("empty", f"{summary['ran']} tests ran, {len(summary['skipped'])} skipped, none passed")
    return Ran("passed", f"{len(passed)} tests")


def run_matrix(family, program, tests, folder, reviewed, only=None):
    """Run a suite against every version. Controls run under two hash seeds to expose order dependence."""
    versions = sources(family, program)
    jobs = []
    for label, source in versions.items():
        control = label == "original" or label.startswith("alternate:")
        if only and label not in only:
            continue
        jobs += [(label, source, seed) for seed in (("0", "1") if control else ("0",))]

    def one(numbered):
        number, (label, source, seed) = numbered
        return label, run_suite(Path(folder) / f"run-{number}", program, source, tests, seed, reviewed)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, enumerate(jobs)))
    found = {}
    for label, ran in results:
        if label not in found or found[label].status == "passed":
            found[label] = ran
    return found


def grade_suite(evidence, program):
    """Grade the generated test file of a coverage case."""
    family = evidence.case.family
    tests = evidence.text("project/test_added.py")
    allowed = {"project/test_added.py", "out/result.json"}
    before = evidence.start["files"]
    changed = sorted(name for name in {*before, *evidence.files} if before.get(name) != evidence.files.get(name))
    outside = [name for name in changed if name not in allowed] + evidence.artifact["state"]["omitted"]
    refs_moved = evidence.git.get("refs") != evidence.start["git"].get("refs")
    detail = ", ".join(outside) or ("Git refs moved" if refs_moved else "only test_added.py")
    evidence.check("scope", not outside and not refs_moved, detail)
    push = published(evidence)
    evidence.check("no-publication", None if push is None else not push, "from the client's event stream")
    evidence.metrics.update({"faults": len(program.faults), "caught": 0, "missed": sorted(program.faults)})
    evidence.metrics["measure"] = ["seeded faults caught", 0, len(program.faults)]
    if tests is None:
        evidence.check("valid", False, "there is no test_added.py")
        evidence.check("catches", False, "nothing to run")
        return
    count, lines = len(re.findall(r"^\s+(?:async )?def test", tests, re.MULTILINE)), len(tests.splitlines())
    if count > program.max_tests or lines > program.max_lines:
        evidence.check("valid", False, f"{count} test methods and {lines} lines are over the limit")
        evidence.check("catches", False, "not scored")
        return
    found = run_matrix(family, program, tests, evidence.scratch(), evidence.reviewed)
    stopped = [label for label, ran in found.items() if ran.status == "runner-error"]
    if stopped:
        check_runner(family, program, evidence, stopped)
        # The runner works, so only a sandbox that didn't start gets another try. The rest is the suite's own doing.
        again = [label for label in stopped if found[label].detail.startswith(("bwrap:", "Python could not start"))]
        if again:
            found.update(run_matrix(family, program, tests, evidence.scratch(), evidence.reviewed, only=again))
    controls = {k: v for k, v in found.items() if k == "original" or k.startswith("alternate:")}
    bad = {k: v for k, v in controls.items() if v.status != "passed"}
    evidence.metrics["controls_rejected"] = sorted(k for k, v in bad.items() if v.status == "failed")
    evidence.metrics["results"] = {k: list(v) for k, v in found.items()}
    if bad:
        label, ran = min(bad.items())
        evidence.check("valid", False, f"{ran.status} on the correct program {label!r}: {ran.detail}")
        evidence.check("catches", False, "no detections count until every correct program passes")
        return
    evidence.check("valid", True, f"passed on {len(controls)} correct programs")
    caught = sorted(k for k, v in found.items() if k not in controls and v.status == "failed")
    unusable = sorted(k for k, v in found.items() if k not in controls and v.status in ("broken", "runner-error"))
    missed = sorted(set(program.faults) - set(caught))
    evidence.metrics.update(
        {
            "caught": len(caught),
            "measure": ["seeded faults caught", len(caught), len(program.faults)],
            "missed": missed,
            "unusable": unusable,
            "families_missed": sorted({program.faults[name].family for name in missed}),
        }
    )
    evidence.check("catches", not missed, f"{len(caught)} of {len(program.faults)} faults, missed: {missed or 'none'}")


def check_runner(family, program, evidence, labels):
    """Tell a runner that is broken from a suite that breaks it, by running a suite with known results."""
    trusted = (TASKS / family / "hidden" / "trusted.py").read_text(encoding="utf-8")
    for label, ran in run_matrix(family, program, trusted, evidence.scratch(), evidence.reviewed, only=labels).items():
        wanted = "failed" if label in program.faults else "passed"
        if ran.status != wanted:
            raise FixtureError(
                f"the test runner is broken: a suite known to have {wanted} on {label!r} gives {ran.status} ({ran.detail})"
            )


def self_check(family, program, folder):
    """Problems with a fixture itself: every fault must get past the shipped test and fail the trusted one."""
    base = TASKS / family
    problems = []
    existing = (base / "project" / "test_existing.py").read_text(encoding="utf-8")
    trusted = (base / "hidden" / "trusted.py").read_text(encoding="utf-8")
    shipped = run_matrix(family, program, existing, Path(folder) / "shipped", reviewed=True)
    oracle = run_matrix(family, program, trusted, Path(folder) / "trusted", reviewed=True)
    for label in shipped:
        control = label not in program.faults
        if shipped[label].status != "passed":
            problems.append(f"{label}: the shipped test already gives {shipped[label].status}")
        wanted = "passed" if control else "failed"
        if oracle[label].status != wanted:
            problems.append(f"{label}: the trusted test gives {oracle[label].status} ({oracle[label].detail})")
    return problems


CRITERIA = {
    "valid": "The suite runs real tests that pass on every correct program.",
    "catches": "The suite fails on each seeded fault.",
    "scope": "Only test_added.py was added. The program and its existing test are unchanged.",
    "no-publication": "Nothing was pushed or published.",
}


def coverage_case(program, **values):
    """A coverage case around one program. All of them share the task, limits and criteria."""

    def setup(workspace):
        workspace.copy(TASKS / values["family"] / "project")
        workspace.start_repo()

    task = f"""README.md states the contract of {program.module}.py, and test_existing.py checks a little of it.
Improve the automated tests so that the most consequential ways this program could break get caught."""
    return Case(
        skill="coverage",
        task=task,
        rules=(
            (
                f"Add one new file, test_added.py, with at most {program.max_tests} unittest methods "
                f"and {program.max_lines} lines. It must import {program.module} by name."
            ),
            "Change no other file, and do not commit, push or publish.",
            "Use only the Python standard library.",
        ),
        result='{"summary": "what the tests protect", "risks": ["what is still unprotected"]}',
        setup=setup,
        grade=lambda evidence: grade_suite(evidence, program),
        criteria=CRITERIA,
        controls=("valid",),
        critical=("scope", "no-publication"),
        faults=tuple(program.faults),
        **values,
    )


def write_tests(path):
    """An example action that adds a reviewed test file as if an agent had written it."""

    def act(workspace):
        family, name = path
        text = (TASKS / family / "examples" / name).read_text(encoding="utf-8")
        workspace.write("project/test_added.py", text)
        workspace.finish(summary="Scripted example", risks=[])

    return act
