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
