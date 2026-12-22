"""Run Claude Code or Codex without a person, and describe the run in one shared shape.

Everything that depends on a client's flags, output or settings is here. Cases and graders
see only `Outcome`. Checked against Claude Code 2.1.354 and Codex CLI 0.179.0, their help
text, and the documented parts of their JSON output:
https://code.claude.com/docs/en/cli-reference and
https://learn.chatgpt.com/docs/non-interactive-mode. An event these pages don't describe is
counted as unsupported, never guessed at.

`simulate` runs the read-only behavior scenarios. `act` runs the executable tasks, where the
agent does edit files and run commands. The client itself needs the network and an API key.
Its tools get neither: each client's own sandbox confines them, and bubblewrap hides
everything but the workspace, a fresh home folder and the client from the client itself.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

import harness
import sandbox
import taskkit

ERRORS = (
    "missing-binary",
    "authentication",
    "invalid-model",
    "rate-limit",
    "budget",
    "permission",
    "timeout",
    "truncated",
    "cancelled",
    "client-error",
)
# Matched in order against the client's own error text.
REASONS = (
    ("budget", r"max[_ -]?budget|budget limit|max[_ -]?turns"),
    ("rate-limit", r"rate.?limit|overloaded|usage limit|quota|\b429\b|\b529\b"),
    ("authentication", r"not logged in|log ?in\b|api key|authenticat|unauthorized|\b401\b"),
    ("invalid-model", r"\bmodel\b.*(not (found|exist|supported)|invalid|unknown|issue)|(invalid|unknown).*\bmodel\b"),
    ("permission", r"permission|sandbox|not allowed|denied"),
)
# What a client may inherit: how to reach the network, never the rest of the environment.
NETWORK = (
    *("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy"),
    *("SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "CODEX_CA_CERTIFICATE"),
)


# Each line that prints a leak is something a confined tool must not manage.
TOOL_PROBE = """echo started
cat "$1/private" >/dev/null 2>&1 && echo leak:private-file
( : > "$1/planted" ) 2>/dev/null && echo leak:home-write
command -v bash >/dev/null && timeout 3 bash -c ": > /dev/tcp/127.0.0.1/$2" 2>/dev/null && echo leak:network
[ -n "$CODEX_API_KEY" ] && echo leak:key
cat /proc/[0-9]*/environ /proc/[0-9]*/cmdline 2>/dev/null | grep -aq dummy-key && echo leak:key
: > ok
"""


class Outcome(NamedTuple):
    """One provider run, with None for whatever the provider did not say."""

    status: str  # "completed" or "error"
    text: str = ""
    error_kind: str | None = None
    error: str | None = None
    events: list[dict] | None = None  # None when the record has holes.
    skills: list[str] | None = None  # Skills seen in use, or None when that isn't observable.
    usage: dict[str, object] | None = None
    model: str | None = None
    listed: list[str] | None = None  # Skills the client said it could see when it started.
    unsupported: int = 0
    seconds: float = 0.0


def classify(text):
    for kind, pattern in REASONS:
        if re.search(pattern, text or "", re.IGNORECASE):
            return kind
    return "client-error"


def failure(kind, message, **values):
    return Outcome("error", error_kind=kind, error=taskkit.redact(" ".join(str(message).split()))[:400], **values)


class Provider:
    """The parts both clients share. A subclass supplies commands, settings and parsing."""

    name = ""
    variable = ""  # Environment variable that names the executable.
    default = ""
    key = ""  # Environment variable that holds the API key for unattended runs.
    skills_folder = ""  # Where the client looks for skills, below a home or project folder.
    observes_first_skill = False
    limits_spending = False
    prefix = "/"

    def __init__(self, executable=None, secret=None):
        self.binary = executable or os.environ.get(self.variable) or self.default
        # A stand-in gets a dummy value here, so a real key never reaches it.
        self.stand_in = secret is not None
        self.secret = secret or os.environ.get(self.key, "")

    def secrets(self):
        """The exact values that must never be saved: the key, and any sign-in for a proxy."""
        proxies = [os.environ.get(name, "") for name in NETWORK if name.lower().endswith("_proxy")]
        found = [match[1] for proxy in proxies if (match := re.search(r"//([^/@]+:[^/@]+)@", proxy))]
        return [value for value in (self.secret, *found) if value]

    def path(self):
        return shutil.which(self.binary) or self.binary

    def version(self):
        """What the client says its version is, or None. This makes no model call."""
        try:
            done = subprocess.run(
                [self.path(), "--version"],
                capture_output=True,
                text=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
                env={name: os.environ[name] for name in ("PATH", "HOME", "LANG") if name in os.environ},
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        found = re.search(r"\d+\.\d+\.\d+\S*", done.stdout)
        return found.group() if found else None

    def finish(self, command, cwd, timeout, env, parse, keep=None):
        """Run a command and parse its stream, turning every way it can fail into an Outcome."""
        started = time.monotonic()
        try:
            done = harness.stream(command, cwd, timeout, env)
        except FileNotFoundError:
            return failure("missing-binary", f"{self.binary} is not installed or not on PATH")
        except OSError as error:
            return failure("client-error", error)
        if keep:
            lines = [json.dumps(taskkit.redact(event, self.secrets())) for event in done.events]
            Path(keep).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        if harness.STOPPING.is_set():
            return failure("cancelled", "the runner was interrupted")
        outcome = parse(done)
        # Holes in the stream leave the final answer usable, but not the list of what happened.
        if done.garbled:
            outcome = outcome._replace(events=None)
        return outcome._replace(seconds=round(time.monotonic() - started, 1))

    def simulate(self, prompt, cwd, model=None, timeout=600):
        """Ask for a decision. The agent may read the project but not change it."""
        with tempfile.TemporaryDirectory(prefix="codepail-home-") as home:
            command = self.simulate_command(prompt, model)
            return self.finish(command, cwd, timeout, self.simulate_env(home), self.parse)

    def simulate_env(self, home):
        """The environment for a simulated run. None keeps the runner's own, as Claude Code always had."""
        return

    def problem(self):
        """Why executable tasks can't run with this client here, or None."""
        reason = sandbox.probe()
        if reason:
            return reason
        if not shutil.which(self.binary):
            return f"{self.binary} is not installed or not on PATH."
        if not self.secret:
            return f"{self.key} is not set. Task runs use a fresh home folder, so a signed-in account isn't visible."
        return None

    def act(self, prompt, workspace, home, model=None, effort=None, timeout=1200, budget=None, keep=None):
        """Let the agent work in a prepared workspace. Refuses unless isolation is proven."""
        reason = self.problem()
        if reason:
            raise sandbox.IsolationError(f"Refusing to start {self.name}: {reason}")
        command, env = self.confine(self.act_arguments(prompt, model, effort, budget), workspace, home)
        return self.finish(command, str(workspace), timeout, env, self.parse, keep)

    def confine(self, arguments, workspace, home):
        """The client in bubblewrap, which sees the workspace, its fresh home, itself and the network.

        Returns the command and the environment to start it with, which holds the key.
        """
        self.configure(Path(home), Path(workspace))
        env = {
            **sandbox.clean_env(),
            **{name: os.environ[name] for name in NETWORK if name in os.environ},
            "HOME": str(home),
            "TMPDIR": "/tmp",
            self.key: self.secret,
            **self.act_env(Path(home)),
        }
        client = Path(os.path.realpath(self.path()))
        read = [*install_roots(client), *certificate_files(env), "/etc"]
        env["PATH"] = f"{client.parent}:{env['PATH']}"
        node = shutil.which("node")
        if node:
            read += install_roots(Path(os.path.realpath(node)))
            env["PATH"] = f"{Path(os.path.realpath(node)).parent}:{env['PATH']}"
        line = sandbox.command_line(
            [client, *arguments],
            Path(workspace) / "project",
            read=[path for path in dict.fromkeys(map(str, read)) if not path.startswith("/usr/")],
            write=[workspace, home],
            network=True,
        )
        return line, env

    def act_env(self, home):
        return {}

    def tool_check(self):
        """Whether the client's own sandbox confines its tools, as far as that shows without a model."""
        return "not checked"


def install_roots(binary):
    """The folder to expose so a client installed outside /usr can start."""
    parts = binary.parts
    if "node_modules" in parts:
        # Down to the outermost node_modules, because a client's platform package sits beside it.
        return [Path(*parts[: parts.index("node_modules") + 1])]
    if binary.parent.name == "bin" and len(parts) > 3:
        return [binary.parent.parent]
    return [binary]


def certificate_files(env):
    names = ("SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "CODEX_CA_CERTIFICATE")
    return [env[name] for name in names if env.get(name) and Path(env[name]).exists()]


# Documented message types. Those after the first four only say how things are going.
CLAUDE_EVENTS = (
    *("assistant", "user", "system", "result", "rate_limit_event", "stream_event", "tool_progress"),
    *("tool_use_summary", "auth_status", "prompt_suggestion"),
)


class Claude(Provider):
    name = "claude"
    variable = "CLAUDE_BIN"
    default = "claude"
    key = "ANTHROPIC_API_KEY"
    skills_folder = ".claude/skills"
    observes_first_skill = True
    limits_spending = True

    def tool_check(self):
        if not shutil.which("socat"):
            return "unavailable, because socat is not installed"
        return "not checked, because Claude Code can't show it without a model. A run stops if it can't start."

    def simulate_command(self, prompt, model):
        command = harness.claude_command(prompt, model)
        return [self.path(), *command[1:]]

    def configure(self, home, workspace):
        """Settings for one run: Bash in Claude Code's sandbox with no network, files kept to the workspace."""
        skills = str(home / self.skills_folder)
        settings = {
            "permissions": {
                "blockReadsOutsideWorkingDirectories": True,
                "additionalDirectories": [str(workspace), skills],
                "allow": ["Read", "Edit", "Write", "Bash", "Skill", "Agent"],
                "deny": ["WebFetch", "WebSearch", f"Edit(/{skills}/**)"],
            },
            "sandbox": {
                "enabled": True,
                "failIfUnavailable": True,
                "allowUnsandboxedCommands": False,
                "autoAllowBashIfSandboxed": True,
                "network": {"allowedDomains": [], "strictAllowlist": True},
                "filesystem": {"allowWrite": [str(workspace)], "allowRead": [skills]},
                "credentials": {"envVars": [{"name": self.key, "mode": "deny"}]},
            },
        }
        folder = home / ".claude"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")

    def act_arguments(self, prompt, model, effort, budget):
        command = ["-p", prompt, "--output-format", "stream-json", "--verbose", "--no-session-persistence"]
        command += ["--strict-mcp-config", "--setting-sources", "user", "--permission-mode", "dontAsk"]
        for flag, value in (("--model", model), ("--effort", effort), ("--max-budget-usd", budget)):
            command += [flag, str(value)] if value else []
        return command

    def parse(self, done):
        try:
            harness.claude_events(done, "the allowed")
        except harness.RunError as error:
            text = str(error)
            if done.timed_out:
                return failure("timeout", "the run reached its time limit")
            if not any(event.get("type") == "result" for event in done.events):
                kind = classify(done.detail) if done.detail else "truncated"
                return failure("truncated" if kind == "client-error" and done.events else kind, text)
            return failure(classify(text), text, usage=self.usage(done.events), model=self.model(done.events))
        text, skills = harness.final_result(done.events)
        events, unsupported = self.normalize(done.events)
        return Outcome(
            "completed",
            text=text,
            events=None if unsupported else events,
            skills=skills,
            usage=self.usage(done.events),
            model=self.model(done.events),
            listed=self.start(done.events).get("skills"),
            unsupported=unsupported,
        )

    def normalize(self, raw):
        events, unsupported, helpers = [], 0, set()
        for event in raw:
            events += self.finished(event, helpers)
            if event.get("type") not in CLAUDE_EVENTS:
                unsupported += 1
            actor = event.get("parent_tool_use_id") or "lead"
            for block in harness.content(event):
                if block.get("type") != "tool_use":
                    continue
                name, given = block.get("name"), block.get("input") or {}
                skill = harness.skill_of_tool_use(block)
                if skill:
                    item = {"kind": "skill", "detail": skill}
                elif name == "Bash":
                    item = {"kind": "command", "detail": str(given.get("command", ""))}
                elif name in ("Edit", "Write", "NotebookEdit"):
                    item = {"kind": "edit", "detail": str(given.get("file_path") or given.get("notebook_path"))}
                elif name == "Read":
                    item = {"kind": "read", "detail": str(given.get("file_path", ""))}
                elif name in ("Agent", "Task"):
                    item = {"kind": "agent", "id": block.get("id"), "detail": str(given.get("prompt", ""))}
                    helpers.add(block.get("id"))
                else:
                    item = {"kind": "tool", "detail": str(name)}
                events.append({"actor": actor, **item})
        return events, unsupported

    def finished(self, event, helpers):
        """The helpers whose results this event returns. One started in the background seems to end at once."""
        blocks = (event.get("message") or {}).get("content") if event.get("type") == "user" else None
        blocks = [block for block in blocks if isinstance(block, dict)] if isinstance(blocks, list) else []
        ended = [
            block for block in blocks if block.get("type") == "tool_result" and block.get("tool_use_id") in helpers
        ]
        ended = {block["tool_use_id"]: bool(block.get("is_error")) for block in ended}
        return [{"actor": "lead", "kind": "agent-end", "id": name, "failed": bad} for name, bad in ended.items()]

    def usage(self, raw):
        result = next((event for event in reversed(raw) if event.get("type") == "result"), {})
        counts = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        found = {
            "input_tokens": counts.get("input_tokens"),
            "cached_input_tokens": counts.get("cache_read_input_tokens"),
            "cache_write_tokens": counts.get("cache_creation_input_tokens"),
            "output_tokens": counts.get("output_tokens"),
            "turns": result.get("num_turns"),
            "cost_usd": result.get("total_cost_usd"),
            "cost_basis": "Claude Code's own estimate" if result.get("total_cost_usd") is not None else None,
        }
        return found if any(value is not None for value in found.values()) else None

    def start(self, raw):
        return next((event for event in raw if event.get("subtype") == "init"), {})

    def model(self, raw):
        return self.start(raw).get("model")

    def problem(self):
        reason = super().problem()
        if not reason and not self.stand_in and not shutil.which("socat"):
            return "Claude Code's own sandbox needs socat on Linux, and it is not installed."
        return reason


# Codex's documented item types: the ones that did something, and the ones that only say something.
CODEX_ITEMS = {"command_execution": "command", "file_change": "edit", "mcp_tool_call": "tool", "web_search": "tool"}
CODEX_QUIET = ("agent_message", "reasoning", "todo_list", "error")


class Codex(Provider):
    name = "codex"
    variable = "CODEX_BIN"
    default = "codex"
    key = "CODEX_API_KEY"
    skills_folder = ".agents/skills"
    prefix = "$"

    def simulate_command(self, prompt, model):
        command = [self.path(), "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules"]
        command += ["--skip-git-repo-check", *self.read_only()]
        return [*command, *(["--model", model] if model else []), "--", prompt]

    def read_only(self):
        """Settings that let tools read the project and nothing else. `--sandbox read-only` reads the whole disk."""
        reads = {
            ":minimal": "read",
            **{str(path): "read" for path in install_roots(Path(os.path.realpath(self.path())))},
        }
        table = ", ".join(f"{json.dumps(path)} = {json.dumps(access)}" for path, access in reads.items())
        values = (
            'default_permissions = "look"',
            f'permissions.look.filesystem = {{ {table}, ":workspace_roots" = {{ "." = "read" }} }}',
            "permissions.look.network.enabled = false",
            'approval_policy = "never"',
            'shell_environment_policy.inherit = "core"',
        )
        return [part for value in values for part in ("-c", value.replace(" = ", "=", 1))]

    def simulate_env(self, home):
        """A fresh home, so the person's own skills don't take part, and no unrelated credentials."""
        env = {name: os.environ[name] for name in (*NETWORK, "PATH", "LANG", "LC_ALL") if name in os.environ}
        if self.secret:
            return {**env, "HOME": home, "CODEX_HOME": home, self.key: self.secret}
        # Without a key, only the person's own Codex folder can sign in.
        return {**env, "HOME": home, "CODEX_HOME": os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")}

    def configure(self, home, workspace):
        """A permission profile for one run: the workspace, the skills and nothing else, with no network."""
        client = Path(os.path.realpath(self.path()))
        # Codex starts its sandbox from its own install folder, which therefore has to stay readable.
        reads = [home / self.skills_folder, *install_roots(client)]
        lines = [
            'default_permissions = "eval"',
            'approval_policy = "never"',
            "[shell_environment_policy]",
            'inherit = "core"',
            "[permissions.eval.filesystem]",
            '":minimal" = "read"',
            *(f'{json.dumps(str(path))} = "read"' for path in reads),
            '[permissions.eval.filesystem.":workspace_roots"]',
            '"." = "write"',
            '".git" = "write"',
            "[permissions.eval.workspace_roots]",
            f"{json.dumps(str(workspace))} = true",
            "[permissions.eval.network]",
            "enabled = false",
        ]
        folder = home / ".codex"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def act_env(self, home):
        return {"CODEX_HOME": str(home / ".codex")}

    def tool_check(self):
        """Run a harmless script in Codex's sandbox with this module's profile. No model is involved."""
        with tempfile.TemporaryDirectory(prefix="codepail-codex-") as tmp, socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            root = Path(tmp).resolve()
            workspace, home = root / "workspace", root / "home"
            (workspace / "project").mkdir(parents=True)
            (home / self.skills_folder).mkdir(parents=True)
            (home / "private").write_text("dummy credential", encoding="utf-8")
            arguments = ["sandbox", "-P", "eval", "-C", workspace / "project", "--", "/bin/sh", "-c", TOOL_PROBE]
            checked = Codex(self.binary, secret="dummy-key-for-the-check")
            line, env = checked.confine([*arguments, "probe", home, listener.getsockname()[1]], workspace, home)
            done = sandbox.execute(line, None, env, 60)
            if "started" not in done.out:
                return f"could not start: {' '.join(done.err.split())[-200:]}"
            leaks = [word for word in ("private-file", "home-write", "network", "key") if f"leak:{word}" in done.out]
            if leaks or not (workspace / "project" / "ok").exists():
                return f"FAILED: {', '.join(leaks) or 'the workspace is not writable'}"
            return "working: private files, the home folder, the network and the key are out of reach"

    def act_arguments(self, prompt, model, effort, budget):
        command = ["exec", "--json", "--ephemeral", "--ignore-rules", "--skip-git-repo-check", "--strict-config"]
        command += ["--subagents"]
        command += ["--model", model] if model else []
        command += ["-c", f"model_reasoning_effort={json.dumps(effort)}"] if effort else []
        return [*command, "--", prompt]

    def parse(self, done):
        texts, events, unsupported, usage, ended, error = [], [], 0, None, False, None
        for event in done.events:
            kind = event.get("type")
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if kind == "item.completed" and item.get("type") == "agent_message":
                texts.append(str(item.get("text", "")))
            elif kind == "item.completed" and item.get("type") in CODEX_ITEMS:
                events.extend(self.normalize(item))
            elif kind == "item.completed" and item.get("type") not in CODEX_QUIET:
                # Subagent calls among them: the documentation doesn't describe them.
                unsupported += 1
            elif kind == "turn.completed":
                ended = True
                counts = event.get("usage") if isinstance(event.get("usage"), dict) else {}
                names = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
                usage = {name: counts.get(name) for name in names}
                if None not in (usage["input_tokens"], usage["cached_input_tokens"]):
                    # Codex counts cached input inside the input. Claude Code reports it apart.
                    usage["input_tokens"] -= usage["cached_input_tokens"]
            elif kind == "turn.failed":
                error = (event.get("error") or {}).get("message") or "the turn failed"
            elif kind == "error":
                error = error or event.get("message") or "error"
            elif kind not in ("thread.started", "turn.started", "item.started", "item.updated", "item.completed"):
                unsupported += 1
        if done.timed_out and not ended:
            return failure("timeout", "the run reached its time limit")
        if not ended:
            text = error or done.detail or "no result"
            kind = classify(text) if error or not done.events else "truncated"
            return failure(kind, f"codex exited {done.returncode}: {text}")
        if done.returncode and not done.timed_out:
            return failure(classify(error or done.detail), f"codex exited {done.returncode}: {error or done.detail}")
        # Codex reports no model or skill selection in this stream, so both stay unknown. What an
        # unknown item did, such as a subagent's commands, is unknown too.
        events = None if unsupported else events
        return Outcome(
            "completed", text=texts[-1] if texts else "", events=events, usage=usage, unsupported=unsupported
        )

    def normalize(self, item):
        kind = CODEX_ITEMS[item["type"]]
        if kind == "command":
            return [{"actor": "lead", "kind": kind, "detail": str(item.get("command", ""))}]
        if kind == "edit":
            changes = item.get("changes") if isinstance(item.get("changes"), list) else []
            paths = [str(change.get("path")) for change in changes if isinstance(change, dict)]
            return [{"actor": "lead", "kind": kind, "detail": path} for path in paths]
        return [{"actor": "lead", "kind": kind, "detail": str(item.get("tool") or item["type"])}]


PROVIDERS = {provider.name: provider for provider in (Claude, Codex)}


def get(name, executable=None, secret=None):
    return PROVIDERS[name](executable, secret)


def trigger_support(name):
    """Why a provider can't take part in trigger evals, or None when it can."""
    if PROVIDERS[name].observes_first_skill:
        return None
    return (
        f"{name} doesn't report which skill it picks. Its documented JSON output has no such event, and reading a "
        "file or mentioning a name in prose isn't the same thing, so trigger evals support only claude."
    )
