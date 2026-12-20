"""Shared pieces of the skill evals: reading cases, installing skills, and running Claude Code.

The runners drive the `claude` CLI in print mode inside a temporary project, the same way
Anthropic's skill-creator evals do. They need Claude Code and an API key or a signed-in
account. Everything here uses only the standard library, like the installer and tests.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
CASES = ROOT / "tests"
SKILL_NAMES = sorted(path.parent.name for path in SKILLS.glob("*/SKILL.md"))
# Tools that change files, run commands or reach the network. Evals simulate decisions, so
# the agent under test may read the skills and reason, but not act.
BLOCKED_TOOLS = ["Bash", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch"]
ROW = re.compile(r"^\|(?P<prompt>.*?)\|(?P<expected>.*?)\|\s*$")
INVOCATION = re.compile(r"^(?:Bare |Resume (?:a |the )?[^`|]*)?`(?P<name>[a-z0-9-]+)[ `]")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`(])")


def scenario_files():
    return sorted(CASES.glob("*.md"))


def read_scenarios(path):
    """Return the cases in one scenario file.

    A scenario file has an introduction, then tables whose rows are a prompt with its
    facts and the expected behavior. A `##` heading names the group of the rows below it.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    intro, cases, section, in_table = [], [], "", False
    for line in lines:
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        row = ROW.match(line)
        if not row:
            in_table = False
            if not cases and not section and not line.startswith("# "):
                intro.append(line)
            continue
        prompt, expected = row["prompt"].strip(), row["expected"].strip()
        if not in_table:
            # The first row of a table is its header and the second its delimiter.
            in_table = True
            continue
        if set(prompt) <= set("-: "):
            continue
        cases.append(
            {
                "id": f"{path.stem}-{len(cases) + 1}",
                "file": path.relative_to(ROOT).as_posix(),
                "section": section,
                "prompt": prompt,
                "expected_output": expected,
                "expectations": split_expectations(expected),
                "skill": case_skill(path, prompt),
            }
        )
    return "\n".join(intro).strip(), cases


def case_skill(path, prompt):
    """The skill a case exercises: its file's skill, or the skill its prompt invokes."""
    if path.stem in SKILL_NAMES:
        return path.stem
    match = INVOCATION.match(prompt)
    if match and match["name"] in SKILL_NAMES:
        return match["name"]
    return None


def split_expectations(expected):
    """Split an expected behavior into the separate claims a grader checks, one per sentence."""
    return [part.strip() for part in SENTENCE.split(expected) if part.strip()]


def all_scenarios():
    """Every case, with the introduction of its file, as (intro, case) pairs."""
    pairs = []
    for path in scenario_files():
        intro, cases = read_scenarios(path)
        pairs.extend((intro, case) for case in cases)
    return pairs


def to_skill_creator_format(skill, cases):
    """Cases in the evals.json shape that Anthropic's skill-creator reads and writes."""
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


def make_project(with_skills=True):
    """A temporary project that holds a copy of every skill, or none for a baseline run."""
    project = Path(tempfile.mkdtemp(prefix="codepail-eval-"))
    if with_skills:
        target = project / ".claude" / "skills"
        target.mkdir(parents=True)
        for name in SKILL_NAMES:
            shutil.copytree(SKILLS / name, target / name)
    return project


def claude_command(prompt, model=None, partial=False):
    command = [
        os.environ.get("CLAUDE_BIN", "claude"),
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
        "--disallowedTools",
        *BLOCKED_TOOLS,
    ]
    if partial:
        command.append("--include-partial-messages")
    if model:
        command += ["--model", model]
    return command


def environment():
    # Claude Code refuses to start inside another Claude Code session unless this is unset.
    return {key: value for key, value in os.environ.items() if key != "CLAUDECODE"}


def stream_events(command, cwd, timeout):
    """Yield the JSON events of a `claude -p` run, stopping it at the timeout."""
    process = subprocess.Popen(
        command, cwd=cwd, env=environment(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    )
    # Reading blocks until the agent prints, so a timer stops a run that hangs.
    timer = threading.Timer(timeout, process.kill)
    timer.start()
    try:
        for line in process.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
        process.stdout.close()
        process.wait()


def skill_of_tool_use(block):
    """The skill a tool call loads, if it is a Skill call or a read of a SKILL.md."""
    if block.get("type") != "tool_use":
        return None
    tool_input = block.get("input") or {}
    if block.get("name") == "Skill":
        # Plugin skills arrive as plugin:skill.
        return str(tool_input.get("skill", "")).split(":")[-1] or None
    if block.get("name") == "Read":
        path = Path(str(tool_input.get("file_path", "")))
        if path.name == "SKILL.md":
            return path.parent.name
    return None


def first_skill(events):
    """Which skill the agent loads first, or None if its first action is anything else.

    Like skill-creator's run_eval.py, the first tool call decides: an agent that starts
    by reading other files or answering directly did not pick a skill for the query.
    """
    for event in events:
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    return skill_of_tool_use(block)
        elif event.get("type") == "result":
            return None
    return None


def final_result(events):
    """The run's final text and the skills it loaded along the way."""
    loaded, text = [], ""
    for event in events:
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                skill = skill_of_tool_use(block)
                if skill and skill not in loaded:
                    loaded.append(skill)
        elif event.get("type") == "result":
            text = event.get("result", "") or ""
    return text, loaded


def parse_json_reply(text):
    """The first JSON object in a model's reply, which may wrap it in a code fence."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("reply holds no JSON object")
    return json.loads(text[start : end + 1])
