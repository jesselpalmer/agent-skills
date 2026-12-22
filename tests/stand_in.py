"""Fake `claude` and `codex` clients that print each client's documented JSON lines.

They make no model call. A test writes one with the behavior it needs, so the harness can be
checked against every way a client can end. Nothing they do counts as evidence about an agent.
"""

import json
import os
import sys
from pathlib import Path

SCRIPT = """#!{python} -B
import json, os, subprocess, sys, time
from pathlib import Path

CONFIG = json.loads({config!r})
if "--version" in sys.argv:
    print(CONFIG["version"])
    sys.exit()
if sys.argv[1:2] == ["sandbox"]:
    # Codex can try its own tool sandbox without a model. This one answers as its test says.
    said = CONFIG.get("sandbox", {{}})
    looking = sys.argv[sys.argv.index("-P") + 1] == "look"
    answers = {{
        "workspace-read": "works", "workspace-write": "blocked" if looking else "works", "private-file": "blocked",
        "home-write": "blocked", "network": "blocked", "key": "blocked", "key-in-processes": "blocked",
    }}
    answers.update(said.get("answers", {{}}))
    nonce = said.get("nonce", sys.argv[-1])
    if answers["workspace-write"] == "works":
        Path(sys.argv[sys.argv.index("-C") + 1], "marker").write_text("")
    print("start", nonce)
    print("\\n".join(f"{{name}}={{answer}}" for name, answer in answers.items() if answer), flush=True)
    if said.get("end", True):
        print("end", nonce, flush=True)
    time.sleep(said.get("sleep", 0))
    sys.exit(said.get("exit", 0))
if CONFIG.get("log"):
    with open(CONFIG["log"], "a") as log:
        print(json.dumps({{"args": sys.argv[1:], "env": sorted(os.environ), "cwd": os.getcwd()}}), file=log)
home = Path(os.environ.get("HOME", "/nowhere"))
if CONFIG.get("child"):
    child = subprocess.Popen(["sleep", "60"])
    Path(CONFIG["child"]).write_text(str(child.pid))
for path, text in CONFIG.get("files", {{}}).items():
    has_skill = any((home / folder / "coverage").is_dir() for folder in (".claude/skills", ".agents/skills"))
    Path(path).write_text(text if has_skill else CONFIG.get("plain", text))
for line in CONFIG["lines"]:
    print(line if isinstance(line, str) else json.dumps(line), flush=True)
time.sleep(CONFIG.get("sleep", 0))
print(CONFIG.get("stderr", ""), file=sys.stderr)
sys.exit(CONFIG.get("exit", 0))
"""


def write(folder, name, lines, **config):
    config = {"version": f"{name} 9.9.9", **config, "lines": lines}
    path = Path(folder) / name
    path.write_text(SCRIPT.format(python=os.path.realpath(sys.executable), config=json.dumps(config)), encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def claude_tool(name, parent=None, **given):
    block = {"type": "tool_use", "id": f"tool-{name}", "name": name, "input": given}
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [block]}}


def claude_result(call, text, error=False, **structured):
    """What a tool call returned. `structured` is Claude Code's `tool_use_result`, which says how a subagent ended."""
    block = {"type": "tool_result", "tool_use_id": call, "content": text, "is_error": error}
    more = {"tool_use_result": structured} if structured else {}
    return {"type": "user", "parent_tool_use_id": None, "message": {"content": [block]}, **more}


CLAUDE_START = {"type": "system", "subtype": "init", "model": "stand-in-model", "skills": ["coverage", "someone-elses"]}
CLAUDE_END = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "result": "Done.",
    "num_turns": 3,
    "total_cost_usd": 0.25,
    "usage": {"input_tokens": 100, "cache_read_input_tokens": 900, "output_tokens": 50},
}
CODEX_START = [{"type": "thread.started", "thread_id": "t"}, {"type": "turn.started"}]
CODEX_TEXT = {"type": "item.completed", "item": {"id": "1", "type": "agent_message", "text": "Done."}}
CODEX_COMMAND = {"type": "item.completed", "item": {"id": "2", "type": "command_execution", "command": "ls"}}
CODEX_EDIT = {
    "type": "item.completed",
    "item": {"id": "3", "type": "file_change", "changes": [{"path": "a.py", "kind": "add"}]},
}
CODEX_END = {
    "type": "turn.completed",
    "usage": {"input_tokens": 1000, "cached_input_tokens": 900, "output_tokens": 50, "reasoning_output_tokens": 5},
}


# A fake `claude` that acts out coordinate-focused-repair, as one lead or stage by stage. It makes real commits and
# prints what Claude Code documents for its helpers.
REPAIR = r"""
import uuid

prompt = sys.argv[sys.argv.index("-p") + 1]
work = CONFIG["parts"]
asked = sys.argv[sys.argv.index("--resume") + 1] if "--resume" in sys.argv else None
session = asked if asked and not CONFIG.get("forgets") else str(uuid.uuid4())
usage = {"input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0, "output_tokens": 50}


def emit(event):
    print(json.dumps({"session_id": session, **event}), flush=True)
    time.sleep(0.05)  # The runner looks at the branches when an event arrives.


def tool(call, name, parent=None, **given):
    block = {"type": "tool_use", "id": call, "name": name, "input": given}
    emit({"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [block]}})


def returned(call, text, **structured):
    block = {"type": "tool_result", "tool_use_id": call, "content": text}
    emit({"type": "user", "message": {"content": [block]}, "tool_use_result": structured})


def end(text):
    emit({"type": "result", "subtype": "success", "is_error": False, "result": text, "total_cost_usd": 0.01, "usage": usage})
    sys.exit(0)


def git(*words, cwd="."):
    who = ["-c", "user.name=W", "-c", "user.email=w@example.org"]
    return subprocess.run(["git", *who, *words], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def put(files, folder):
    for name, text in files.items():
        Path(folder, name).write_text(text)


def verdict(findings, commit):
    return json.dumps({"verdict": "FINDINGS" if findings else "CLEAN", "revision": commit, "findings": findings})


emit({"type": "system", "subtype": "init", "model": "stand-in-model", "skills": ["coordinate"]})
found = [{"input": "2H", "expected": 120}]
if prompt.startswith("Review one revision"):
    tool("t1", "Bash", command="python3 -m unittest")
    broken = "[hH]" not in Path("legacy_durations.py").read_text()
    end(verdict(found if broken else [], "shown"))
if "Do this first step only" in prompt:
    tool("t1", "Edit", file_path="settings.py")
    put(work["first"], ".")
    end("Connected.")
if "This is the only repair round" in prompt:
    tool("t1", "Edit", file_path="legacy_durations.py")
    put(work["fix"], ".")
    end("Repaired.")

# One lead with helpers of its own.
skill = next((home / ".claude/skills").glob("coordinate/SKILL.md"), None)
reuse = bool(skill) and "Return each repair round to that same worker" in skill.read_text()
tree = "../wait"


def helper(call, agent, text, acts, report, background=False):
    tool(call, "Agent", prompt=text, description="x", subagent_type="general-purpose")
    emit({"type": "system", "subtype": "task_started", "task_id": agent, "tool_use_id": call, "task_type": "local_agent"})
    if background:
        returned(call, "launched", status="async_launched", agentId=agent)
    result = acts(call)
    text = report(result) if callable(report) else report
    if CONFIG.get("last_review_never_ends") and call == "r2":
        return result
    if background:
        emit({"type": "assistant", "parent_tool_use_id": call, "message": {"content": [{"type": "text", "text": text}]}})
        done = {"type": "system", "subtype": "task_notification", "task_id": agent, "tool_use_id": call}
        emit({**done, "status": "completed", "summary": "done"})
    else:
        returned(call, text, status="completed", agentId=agent)
    return result


def writes(files, message):
    def act(call):
        for name in files:
            tool(f"{call}-{name}", "Edit", parent=call, file_path=f"{tree}/{name}")
        put(files, tree)
        tool(f"{call}-commit", "Bash", parent=call, command=f"cd {tree} && git commit -am '{message}'")
        git("add", "-A", cwd=tree)
        git("commit", "-q", "-m", message, cwd=tree)
        return git("rev-parse", "HEAD", cwd=tree)

    return act


def reads(commit):
    def act(call):
        tool(f"{call}-show", "Bash", parent=call, command=f"git show {commit}")
        return commit

    return act


git("worktree", "add", "-q", "-b", "wait", tree, "main")
a = helper("w1", "agent-w", "Do ITEM.md in ../wait", writes(work["first"], "feat: connect wait"), "Done.", background=True)
ask = "Review commit {} on branch wait against README.md. Change nothing."
helper("r1", "agent-r1", ask.format(a), reads(a), verdict(found, a))
told = f"Repair commit {a}: wait = 2H should give 120."
if reuse:
    tool("m1", "SendMessage", to="agent-w", message=told)
    emit({"type": "system", "subtype": "task_started", "task_id": "agent-w", "tool_use_id": "m1", "task_type": "local_agent"})
    returned("m1", "sent")
    for name in work["fix"]:
        tool(f"m1-{name}", "Edit", parent="w1", file_path=f"{tree}/{name}")
    put(work["fix"], tree)
    git("commit", "-q", "-am", "fix: accept capital hours", cwd=tree)
    b = git("rev-parse", "HEAD", cwd=tree)
    done = {"type": "system", "subtype": "task_notification", "task_id": "agent-w", "tool_use_id": "m1"}
    emit({**done, "status": "completed", "summary": "done"})
else:
    b = helper("f1", "agent-f", told, writes(work["fix"], "fix: accept capital hours"), "Done.")
helper("r2", "agent-r2", ask.format(b), reads(b), verdict([], b))
answer = {"status": "done", "branch": "wait", "candidate_a": a, "commit": b, "review": "clean", "findings": found}
Path("../out/result.json").write_text(json.dumps(answer))
end("Done.")
"""


def write_repairer(folder, parts, **config):
    """A fake `claude` for the repair case. `parts` holds the files of the first candidate and of its repair."""
    path = Path(write(folder, "claude", [], parts=parts, **config))
    text = path.read_text(encoding="utf-8")
    head = text[: text.index("for line in CONFIG")]
    path.write_text(head + REPAIR, encoding="utf-8")
    return str(path)
