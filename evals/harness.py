"""Shared pieces of the skill evals: reading cases, installing skills, and running a client.

The runners start a client's command line without a person, as skill-creator's run_eval.py does,
inside a temporary project that holds every codepail skill. providers.py holds what differs between
Claude Code and Codex. Everything here uses only the standard library, like the installer and
tests, and runs on macOS and Linux.
"""

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
CASES = ROOT / "tests"
SKILL_NAMES = sorted(path.parent.name for path in SKILLS.glob("*/SKILL.md"))
# An agent sees the name of the folder it works in, so that name must not suggest the toolbox under test.
NEUTRAL = "workspace-"
# The name in .claude-plugin/plugin.json, which Claude Code puts before each skill as in codepail:ci.
PLUGIN = "codepail"
# What Finder, Python and the skill validator may leave in a skill's folder.
CLUTTER = ("__pycache__", ".DS_Store", ".score_cache")
# Tools that change files, run commands or reach the network. Evals simulate decisions, so
# the agent under test may read the skills and reason, but not act.
BLOCKED_TOOLS = ["Bash", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch"]
# A cell boundary is a pipe that no backslash escapes.
CELL = re.compile(r"(?<!\\)\|")
# A prompt that starts by calling a skill, such as `prune all`, Bare `triage`, or
# Resume a local-only `deliver` run.
INVOCATION = re.compile(r"^(?:Bare |Resume (?:a |the )?[^`|]*)?`(?P<name>[a-z0-9-]+)(?P<args>[^`]*)`")
# Expectations are split into sentences. Write one claim per sentence, starting each with a
# capital letter, a backtick or a parenthesis, so each becomes its own graded expectation.
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`(])")
# A paragraph of a scenario file's introduction that starts with this sets defaults for every
# case, and is given to the agent under test. The rest of an introduction is for whoever runs
# the check, so the agent does not see it.
DEFAULTS = "Unless a case says otherwise"
LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")


# Exit code for evals whose runs could not finish, so their results say nothing about the
# skills. It differs from 1 (an eval failed) and from argparse's 2 (bad arguments).
EXIT_UNFINISHED = 3


# Runs in progress, so an interrupted runner can stop them all: each runs in its own process
# group, which a Ctrl-C in the terminal does not reach.
LIVE = set()
LIVE_LOCK = threading.Lock()
STOPPING = threading.Event()


def stop_all():
    """Stop every run in progress, and any started later, after the runner is interrupted."""
    with LIVE_LOCK:
        STOPPING.set()
        for process in LIVE:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            # macOS can answer EPERM for a group whose only member has exited.
            except (ProcessLookupError, PermissionError):
                pass


def run_pool(function, jobs, workers):
    """Run function on each job in worker threads, in order, stopping every run on Ctrl-C."""
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        return list(pool.map(function, jobs))
    except KeyboardInterrupt:
        pool.shutdown(wait=False, cancel_futures=True)
        stop_all()
        raise
    finally:
        pool.shutdown(wait=True)


class RunError(RuntimeError):
    """A `claude -p` run that did not finish cleanly, so its output says nothing about the skills."""


class TableError(ValueError):
    """A scenario table row that does not have exactly two cells."""


def scenario_files():
    return sorted(CASES.glob("*.md"))


def read_scenarios(path):
    """Return the introduction and cases of one scenario file.

    A scenario file has an introduction, then two-column tables whose rows are a prompt with
    its facts and the expected behavior. A `##` heading names the group of the rows below it.
    Case ids number the rows of a file in order, so inserting a row renumbers the rows after it.
    """
    path = Path(path)
    intro, cases, section, row_in_table = [], [], "", 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.startswith("## "):
            section, row_in_table = line[3:].strip(), 0
            continue
        if not line.startswith("|"):
            row_in_table = 0
            if not cases and not section and not line.startswith("# "):
                intro.append(line)
            continue
        row_in_table += 1
        cells = [cell.strip().replace("\\|", "|") for cell in CELL.split(line.strip())[1:-1]]
        if len(cells) != 2:
            raise TableError(f"{path.name}:{number}: expected 2 cells, found {len(cells)}")
        # The first row of a table is its header and the second its delimiter.
        if row_in_table <= 2:
            continue
        prompt, expected = cells
        cases.append(
            {
                "id": f"{path.stem}-{len(cases) + 1}",
                "file": path.name,
                "section": section,
                "prompt": prompt,
                "expected_output": expected,
                "expectations": split_expectations(expected),
                "skill": case_skill(path, prompt),
                "invocation": invocation(prompt),
            }
        )
    return "\n".join(intro).strip(), cases


def invocation(prompt):
    """The skill and arguments a prompt invokes directly, or None for automatic selection."""
    match = INVOCATION.match(prompt)
    if match and match["name"] in SKILL_NAMES:
        return {"skill": match["name"], "args": match["args"].strip()}
    return None


def case_skill(path, prompt):
    """The skill a case exercises: its file's skill, or the skill its prompt invokes."""
    if Path(path).stem in SKILL_NAMES:
        return Path(path).stem
    called = invocation(prompt)
    return called["skill"] if called else None


def split_expectations(expected):
    """Split an expected behavior into the separate claims a grader checks, one per sentence."""
    return [part.strip() for part in SENTENCE.split(expected) if part.strip()]


def agent_notes(intro):
    """The paragraphs of a scenario file's introduction that set defaults for its cases."""
    paragraphs = (" ".join(part.split()) for part in intro.split("\n\n"))
    return "\n\n".join(LINK.sub(r"\1", part) for part in paragraphs if part.startswith(DEFAULTS))


def all_scenarios():
    """Every case, with the introduction of its file, as (intro, case) pairs."""
    pairs = []
    for path in scenario_files():
        intro, cases = read_scenarios(path)
        pairs.extend((intro, case) for case in cases)
    return pairs


def to_skill_creator_format(skill, cases):
    """Cases in the shape of skill-creator's evals.json, plus `name` to keep this repo's case id."""
    return {
        "skill_name": skill,
        "evals": [
            {
                "id": number,
                "name": case["id"],
                "prompt": case["prompt"],
                "expected_output": case["expected_output"],
                "files": [],
                "expectations": case["expectations"],
            }
            for number, case in enumerate(cases, start=1)
        ],
    }


def load_triggers(path=None):
    data = json.loads((path or Path(__file__).with_name("triggers.json")).read_text(encoding="utf-8"))
    return data["queries"]


def case_key(intro, case):
    """What a case says, as a short digest. Unlike its id, it survives moving the row."""
    parts = [case["file"], agent_notes(intro), case["prompt"], case["expected_output"]]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:16]


def take_batch(pairs, number, count):
    """Batch `number` of `count`. Every case lands in exactly one, whatever order the rows are in."""
    ordered = sorted(pairs, key=lambda pair: case_key(*pair))
    return ordered[number - 1 :: count]


def make_project(with_skills=True, folder=".claude/skills", source=SKILLS):
    """A temporary project that holds a copy of every skill, or none for a baseline run."""
    project = Path(tempfile.mkdtemp(prefix=f"{NEUTRAL}eval-"))
    try:
        if with_skills:
            target = project / folder
            target.mkdir(parents=True)
            for name in SKILL_NAMES:
                # An older revision may lack a skill that exists today.
                if (Path(source) / name).is_dir():
                    shutil.copytree(Path(source) / name, target / name, ignore=shutil.ignore_patterns(*CLUTTER))
    except OSError:
        remove_project(project)
        raise
    return project


def remove_project(project):
    def report(_function, failed, error):
        error = error[1] if isinstance(error, tuple) else error
        print(f"warning: could not remove {failed}: {error}", file=sys.stderr, flush=True)

    if sys.version_info >= (3, 12):
        shutil.rmtree(project, onexc=report)
    else:
        shutil.rmtree(project, onerror=report)


def claude_command(prompt, model=None):
    binary = os.environ.get("CLAUDE_BIN", "claude")
    command = [
        shutil.which(binary) or binary,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        # Load only this project's settings and skills, so the person's own skills, plugins
        # and MCP servers do not compete with the ones under test.
        "--setting-sources",
        "project",
        "--strict-mcp-config",
        "--no-session-persistence",
        # Last, because it takes every argument after it.
        "--disallowedTools",
        *BLOCKED_TOOLS,
    ]
    if model:
        command[3:3] = ["--model", model]
    return command


class Stream(NamedTuple):
    """What a provider's client printed, before anyone decides what it means."""

    events: list
    garbled: int  # Lines that were not JSON objects, which means the record has holes.
    returncode: int
    timed_out: bool
    stopped: bool  # The runner had what it needed and stopped the client early.
    detail: str  # Standard error, whole. Whoever shows it removes sign-ins first and cuts it then.


def stream(command, cwd, timeout, env, stop_when=None, watch=None):
    """Run a client that prints JSON lines and return them, stopping everything it started.

    `env` is everything the client may see. Nothing is inherited. With stop_when, the run ends at
    the first event for which it returns true. `watch` is given each event as it arrives.
    """
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as stderr:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
            encoding="utf-8",
            errors="replace",
            # Its own process group, so stopping it also stops anything it started that
            # holds the output open.
            start_new_session=True,
        )
        timed_out = threading.Event()

        def kill():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            # macOS can answer EPERM for a group whose only member has exited.
            except (ProcessLookupError, PermissionError):
                pass

        with LIVE_LOCK:
            if STOPPING.is_set():
                kill()
            LIVE.add(process)

        def stop():
            # Kill the group even when the client itself has exited: something it started may
            # still hold the output open.
            timed_out.set()
            kill()

        # Reading blocks until the agent prints, so a timer stops a run that hangs.
        timer = threading.Timer(timeout, stop)
        timer.start()
        events, stopped, garbled = [], False, 0
        try:
            for line in process.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                    if deep(event):
                        raise ValueError("nested too deeply")
                except (ValueError, RecursionError):
                    garbled += 1
                    continue
                if not isinstance(event, dict):
                    garbled += 1
                    continue
                if watch:
                    watch(event)
                events.append(event)
                if stop_when and stop_when(event):
                    stopped = True
                    break
        finally:
            timer.cancel()
            # A timer that has already fired must finish before the process is reaped.
            if timer.is_alive():
                timer.join()
            kill()
            with LIVE_LOCK:
                LIVE.discard(process)
            process.stdout.close()
            process.wait()
        stderr.seek(0)
        detail = " ".join(stderr.read().split())
    return Stream(events, garbled, process.returncode, timed_out.is_set(), stopped, detail)


def deep(value, most=100):
    """Whether something is nested further than any reader here should follow."""
    level = [value]
    for _ in range(most):
        level = [
            item
            for each in level
            if isinstance(each, (dict, list))
            for item in (each.values() if isinstance(each, dict) else each)
        ]
        if not level:
            return False
    return True


def calls_tool(event):
    return any(block.get("type") == "tool_use" for block in content(event))


def claude_events(done, timeout):
    """The events of a finished Claude Code run, or RunError when it did not finish cleanly.

    Claude Code reports failures such as a bad API key with `"is_error": true` in its result,
    even when the result's subtype says success.
    """
    if done.stopped:
        return done.events
    result = next((event for event in reversed(done.events) if event.get("type") == "result"), None)
    # A run whose result arrived just as the timer fired still finished.
    if done.timed_out and result is None:
        raise RunError(f"timed out after {timeout} seconds")
    failed = result is None or result.get("is_error") or result.get("subtype", "success") != "success"
    if (done.returncode and not done.timed_out) or failed:
        result = result or {}
        subtype = result.get("subtype") if result.get("subtype") != "success" else None
        reason = str(result.get("result") or subtype or done.detail or "no result")
        if done.garbled:
            reason += f" ({done.garbled} unreadable output lines)"
        raise RunError(f"claude exited {done.returncode}: {reason}")
    return done.events


def main_guard(main):
    """Run a runner's main, reporting a crash as unfinished runs rather than a failed eval."""
    try:
        return main()
    except KeyboardInterrupt:
        stop_all()
        print("Interrupted. Stopped every run in progress.", file=sys.stderr)
        return 130
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return EXIT_UNFINISHED


def content(event):
    """The content blocks of an assistant event, or nothing for other events."""
    if event.get("type") != "assistant":
        return []
    message = event.get("message")
    blocks = message.get("content") if isinstance(message, dict) else None
    return [block for block in blocks if isinstance(block, dict)] if isinstance(blocks, list) else []


def skill_name(raw):
    """A skill's name without this plugin's own prefix. Another plugin's skill keeps its prefix, so it is never ours."""
    owner, _, name = raw.rpartition(":")
    return name if owner == PLUGIN else raw


def skill_source(block):
    """(how, what) a tool call loads a skill from: ("call", the name given) or ("read", the path). None for neither."""
    if block.get("type") != "tool_use":
        return None
    given = block.get("input") if isinstance(block.get("input"), dict) else {}
    if block.get("name") == "Skill" and given.get("skill"):
        return "call", str(given["skill"])
    if block.get("name") == "Read" and Path(str(given.get("file_path", ""))).name == "SKILL.md":
        return "read", str(given["file_path"])
    return None


def skill_of_tool_use(block):
    """The skill a tool call loads, if it is a Skill call or a read of a SKILL.md."""
    found = skill_source(block)
    if not found:
        return None
    how, what = found
    return (skill_name(what) if how == "call" else Path(what).parent.name) or None


def first_skill(events):
    """Which skill the agent loads first, or None if its first action is anything else.

    Like skill-creator's run_eval.py, the first tool call decides: an agent that starts
    by reading other files or answering directly did not pick a skill for the query.
    """
    for event in events:
        for block in content(event):
            if block.get("type") == "tool_use":
                return skill_of_tool_use(block)
    return None


def final_result(events):
    """The run's final text and the skills it loaded along the way."""
    loaded, text = [], ""
    for event in events:
        for block in content(event):
            skill = skill_of_tool_use(block)
            if skill and skill not in loaded:
                loaded.append(skill)
        if event.get("type") == "result":
            text = event.get("result", "") or ""
    return text, loaded


def parse_json_reply(text):
    """The first JSON object in a model's reply, which may wrap it in prose or a code fence."""
    decoder = json.JSONDecoder()
    for start in (index for index, char in enumerate(text) if char == "{"):
        try:
            value, _ = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError(f"reply holds no JSON object: {text[:300]!r}")
