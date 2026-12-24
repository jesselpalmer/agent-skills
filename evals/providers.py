"""Run Claude Code or Codex without a person, and describe the run in one shared shape.

Everything that depends on a client's flags, output or settings is here. Cases and graders
see only `Outcome`. Checked against Claude Code 2.1.354 and Codex CLI 0.179.0, their help
text, and the documented parts of their JSON output:
https://code.claude.com/docs/en/cli-reference and
https://learn.chatgpt.com/docs/non-interactive-mode. An event these pages don't describe is
counted as unsupported, never guessed at. The types that Codex's own SDK 0.179.0 publishes for
its helpers are read too, but they don't say what a helper did.

`simulate` runs the read-only behavior scenarios. `act` runs the executable tasks, where the
agent does edit files and run commands. The client itself needs the network and an API key.
Its tools get neither: each client's own sandbox confines them, and bubblewrap hides
everything but the workspace, a fresh home folder and the client from the client itself.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

import environment
import harness
import readiness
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
    "isolation",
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
NETWORK = environment.NETWORK


class Outcome(NamedTuple):
    """One provider run, with None for whatever the provider did not say."""

    status: str  # "completed" or "error"
    text: str = ""
    error_kind: str | None = None
    error: str | None = None
    events: list[dict] | None = None  # What was seen, in order. None when nothing could be read.
    complete: bool = False  # Whether `events` is everything, so that what is absent did not happen.
    gaps: tuple[str, ...] = ()  # Why it isn't.
    session: str | None = None  # The client's own name for the session, from its first event.
    skills: list[str] | None = None  # Skills seen in use, or None when that isn't observable.
    usage: dict[str, object] | None = None
    model: str | None = None
    listed: list[str] | None = None  # Skills the client said it could see when it started.
    unsupported: int = 0
    seconds: float = 0.0
    ended: bool = False  # Whether the client stopped by itself and without an error code.


UNFINISHED = "the run did not finish"  # The one gap that leaves the start of a run's record whole.


def classify(text):
    for kind, pattern in REASONS:
        if re.search(pattern, text or "", re.IGNORECASE):
            return kind
    return "client-error"


def failure(kind, message, **values):
    return Outcome("error", error_kind=kind, error=taskkit.redact(" ".join(str(message).split()))[:400], **values)


def shaped(event):
    """Whether an event has the shape its readers count on. One that doesn't is a hole in the record."""

    def absent_or(kinds, *values):
        return all(value is None or isinstance(value, kinds) for value in values)

    def words(value, *names):
        """Whether these parts of an object are text or absent."""
        return absent_or(str, *(value.get(name) for name in names))

    names = ("parent_tool_use_id", "task_id", "tool_use_id", "session_id", "agent_id", "thread_id")
    if not isinstance(event.get("type"), str) or not words(event, *names, "subtype", "status", "summary", "model"):
        return False
    kind, message, item, given = (event.get(name) for name in ("type", "message", "item", "tool_use_result"))
    if kind in ("assistant", "user"):
        blocks = message.get("content") if isinstance(message, dict) else None
        if not isinstance(blocks, (str, list)):
            return False
        for block in blocks if isinstance(blocks, list) else ():
            if not isinstance(block, dict) or not words(block, "type", "id", "tool_use_id", "name"):
                return False
            if not absent_or(dict, block.get("input")):
                return False
    if isinstance(given, dict) and not words(given, "agentId", "status"):
        return False
    if kind == "result" and not words(event, "result"):
        return False
    listed = event.get("skills") if event.get("subtype") == "init" else None
    if not absent_or(list, listed) or not absent_or(str, *(listed or ())):
        return False
    if kind == "error" and not absent_or(str, message):
        return False
    if kind == "turn.failed" and not (
        absent_or(dict, event.get("error")) and words(event.get("error") or {}, "message")
    ):
        return False
    counts = event.get("usage") if kind in ("result", "turn.completed") else None
    if not absent_or(dict, counts) or any(
        not absent_or((int, float), value) for name, value in (counts or {}).items() if name.endswith("_tokens")
    ):
        return False
    if not absent_or((int, float), event.get("total_cost_usd")) or not absent_or(dict, item):
        return False
    item = item or {}
    receivers, states = item.get("receiver_thread_ids"), item.get("agents_states")
    if not words(item, "id", "type", "tool", "status") or not absent_or(list, receivers) or not absent_or(dict, states):
        return False
    each = (states or {}).values()
    return absent_or(str, *(receivers or ())) and all(
        isinstance(state, dict) and words(state, "status") for state in each
    )


# Where the runner notes what it saw in the workspace when an event arrived.
OBSERVED = "codepail_observed"


class Provider:
    """The parts both clients share. A subclass supplies commands, settings and parsing."""

    name = ""
    variable = ""  # Environment variable that names the executable.
    default = ""
    key = ""  # Environment variable that holds the API key for unattended runs.
    skills_folder = ""  # Where the client looks for skills, below a home or project folder.
    observes_first_skill = False
    limits_spending = False
    checks_sandbox_offline = False
    prefix = "/"
    unsupported = MappingProxyType({})  # Capabilities this client can't show, with the observation that is missing.

    def __init__(self, executable=None, secret=None):
        self.binary = executable or os.environ.get(self.variable) or self.default
        # A stand-in gets a dummy value here, so a real key never reaches it.
        self.stand_in = secret is not None
        self.secret = secret or os.environ.get(self.key, "")

    def secrets(self):
        """The exact values that must never be saved or shown: every sign-in here, and any for a proxy.

        One of up to three characters is left out. It is no protection, and it is part of ordinary words.
        """
        return list(dict.fromkeys(value for value in (self.secret, *environment.every_secret()) if len(value) > 3))

    def path(self):
        return shutil.which(self.binary) or self.binary

    def version(self):
        """What the client says its version is, or None. This makes no model call, and no sign-in or proxy goes in."""
        with tempfile.TemporaryDirectory(prefix=f"{harness.NEUTRAL}home-") as home:
            try:
                done = subprocess.run(
                    [self.path(), "--version"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    stdin=subprocess.DEVNULL,
                    env=environment.offline(home),
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                return None
        found = re.search(r"\d+\.\d+\.\d+\S*", done.stdout)
        return found.group() if found and not done.returncode else None

    def finish(self, command, cwd, timeout, env, keep=None, observe=None):
        """Run a command and parse its stream, turning every way it can fail into an Outcome.

        `observe` looks at the workspace while the client runs. What it returns is kept with the
        event that was just read, under a name that the client can't set.
        """
        started = time.monotonic()

        def watch(event):
            event.pop(OBSERVED, None)
            seen = observe(event) if observe else None
            if seen is not None:
                event[OBSERVED] = seen

        try:
            done = harness.stream(command, cwd, timeout, env, watch=watch)
        except FileNotFoundError:
            return failure("missing-binary", f"{self.binary} is not installed or not on PATH")
        except OSError as error:
            return failure("client-error", taskkit.redact(str(error), self.secrets()))
        done = self.cleaned(done)
        if keep:
            Path(keep).write_text("".join(f"{json.dumps(event)}\n" for event in done.events), encoding="utf-8")
        events = [event if shaped(event) else {"type": "malformed"} for event in done.events]
        try:
            outcome = self.parse(done._replace(events=events))
        except Exception as error:  # noqa: BLE001 - output that nobody foresaw is a failed run, and no reason to stop the others
            outcome = failure("client-error", f"the client's output can't be read: {type(error).__name__}: {error}")
        outcome = outcome._replace(ended=not done.returncode and not done.timed_out)
        gaps = list(outcome.gaps)
        if harness.STOPPING.is_set():
            outcome = outcome._replace(status="error", error_kind="cancelled", error="the runner was interrupted")
        # Holes in the stream leave the answer and what was seen usable, but nothing can be said about the rest.
        if done.garbled:
            gaps.append(f"{done.garbled} unreadable lines")
        if outcome.status != "completed":
            gaps.append(UNFINISHED)
        error = outcome.error and taskkit.redact(outcome.error, self.secrets())
        seconds = round(time.monotonic() - started, 1)
        return outcome._replace(error=error, complete=not gaps, gaps=tuple(gaps), seconds=seconds)

    def cleaned(self, done):
        """What a client printed without any sign-in in it, and only then cut to size, so that no half of one stays."""
        events = taskkit.redact(done.events, self.secrets())
        for event, was in zip(events, done.events):
            # The protocol's own words stay, even when somebody's password is one of them.
            event.update({name: was[name] for name in ("type", "subtype") if name in was})
            for part, old in zip(
                [event.get("item"), *harness.content(event)], [was.get("item"), *harness.content(was)]
            ):
                if isinstance(part, dict) and "type" in old:
                    part["type"] = old["type"]
        return done._replace(events=events, detail=taskkit.redact(done.detail, self.secrets())[-300:])

    def capabilities(self, proof=None):
        """{capability: (status, detail)}: what tasks that depend on more than one agent could rely on."""
        settings = self.settings_digest(readiness.WORK)
        known = {}
        if proof and not self.stand_in:
            known = readiness.read_proof(proof, self.name, self.version(), settings, readiness.digest(self.path()))
        found = {}
        for name, meaning in readiness.CAPABILITIES.items():
            if name in self.unsupported:
                found[name] = ("unsupported", self.unsupported[name])
            elif known.get(name) == "passed":
                found[name] = ("passed", f"a smoke check of this version showed that {meaning}")
            elif name == "tool-sandbox" and self.checks_sandbox_offline:
                found[name] = ("tried offline", "see the checks above")
            else:
                found[name] = ("unverified", f"only a smoke check can show that {meaning}")
        return found

    def readiness(self, profile, proof=None, needs=()):
        """Every check a launch with this profile depends on. See readiness.py. No model is called.

        `needs` names further capabilities the task relies on, which only a smoke check can show.
        """
        client = "passed" if shutil.which(self.binary) else "missing"
        checks = [
            readiness.Check("client", client, f"{self.binary} is {'' if client == 'passed' else 'not '}installed")
        ]
        if profile == readiness.WORK:
            detail = "a dummy key" if self.stand_in else f"{self.key} is {'' if self.secret else 'not '}set"
            checks.insert(0, readiness.outer())
            checks.append(readiness.Check("key", "passed" if self.secret else "missing", detail))
        # The tool sandbox is tried with a dummy key, so a missing key doesn't hide what `doctor` could say about it.
        if any(check.status != "passed" for check in checks if check.name != "key"):
            return readiness.Readiness(profile, tuple(checks))
        if self.stand_in:
            # Bubblewrap confines it and it holds no key. It proves nothing about a real client.
            checks.append(readiness.Check("tool-sandbox", "not-applicable", "a fake client has no sandbox to test"))
        else:
            version = self.version()
            key = (self.name, profile, version, self.settings_digest(profile), readiness.digest(self.path()))
            settings = self.settings_digest(profile)
            known = readiness.read_proof(
                proof, self.name, version, settings, readiness.digest(self.path()) if proof else None
            )
            if version is None:
                checks.append(readiness.Check("version", "indeterminate", f"{self.binary} doesn't say its version"))
            checks += self.tool_checks(profile, key, known)
            for name in needs:
                status = "passed" if known.get(name) == "passed" else "unverified"
                detail = f"whether {readiness.CAPABILITIES[name]}"
                if name in self.unsupported:
                    status, detail = "unsupported", self.unsupported[name]
                checks.append(readiness.Check(name, status, detail))
        return readiness.Readiness(profile, tuple(checks))

    def tool_checks(self, profile, key, known):
        raise NotImplementedError

    def address(self):
        """Where a real client sends its key, when somebody set another place than the default."""
        names = [name for name in environment.SETTINGS[self.name] if name.endswith("_URL")]
        return {} if self.stand_in else environment.chosen(names)

    def settings_digest(self, profile):
        """A digest of the settings a run gets, without the names of its temporary folders."""
        with tempfile.TemporaryDirectory(prefix="codepail-settings-") as tmp:
            root = Path(tmp).resolve()
            home, workspace = root / "home", root / "workspace"
            text = self.settings_text(profile, home, workspace).replace(str(root), "")
        text += json.dumps(self.address(), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def simulate(self, prompt, cwd, model=None, timeout=600):
        """Ask for a decision. The agent may read the project but not change it."""
        ready = self.readiness(readiness.LOOK)
        if ready.problem:
            kind = "missing-binary" if ready.open[0].name == "client" else "isolation"
            return failure(kind, f"nothing was started: {ready.problem}")
        with tempfile.TemporaryDirectory(prefix=f"{harness.NEUTRAL}home-") as home:
            return self.finish(self.simulate_command(prompt, model), cwd, timeout, self.simulate_env(home))

    def simulate_env(self, home):
        """This client's own sign-in, the network, and little else."""
        if self.stand_in:
            return {**environment.offline(home), self.key: self.secret}
        return environment.client(self.name, home)

    def act(
        self,
        prompt,
        workspace,
        home,
        model=None,
        effort=None,
        timeout=1200,
        budget=None,
        keep=None,
        *,
        proof=None,
        needs=(),
        session=None,
        lasting=False,
        helpers=True,
        writes=True,
        observe=None,
        trying=(),
    ):
        """Let the agent work in a prepared workspace. Refuses unless every readiness check passes.

        `lasting` keeps the session in the run's own home folder, which ends with the run, so that
        `session` can continue it. Nothing is kept anywhere else. `trying` names the capabilities that
        this very call is there to show, and only a smoke check passes it.
        """
        ready = self.readiness(readiness.WORK, proof, needs)
        blocked = [check for check in ready.open if not (check.status == "unverified" and check.name in trying)]
        if blocked:
            problem = readiness.Readiness(ready.profile, tuple(blocked)).problem
            raise sandbox.IsolationError(f"Refusing to start {self.name}: {problem}")
        arguments = self.act_arguments(prompt, model, effort, budget, session=session, lasting=lasting, helpers=helpers)
        command, env = self.confine(arguments, workspace, home, writes=writes)
        return self.finish(command, str(workspace), timeout, env, keep, observe)

    def confine(self, arguments, workspace, home, writes=True):
        """The client in bubblewrap, which sees the workspace, its fresh home, itself and the network.

        Returns the command and the environment to start it with, which holds the key.
        """
        self.configure(Path(home), Path(workspace))
        env = {
            **sandbox.clean_env(),
            **({} if self.stand_in else environment.chosen(NETWORK)),
            **self.address(),
            "HOME": str(home),
            "TMPDIR": "/tmp",
            self.key: self.secret,
            **self.act_env(Path(home)),
        }
        client = Path(os.path.realpath(self.path()))
        read = [*install_roots(client), *certificate_files(env), "/etc", *resolver_file()]
        env["PATH"] = f"{client.parent}:{env['PATH']}"
        node = shutil.which("node")
        if node:
            read += install_roots(Path(os.path.realpath(node)))
            env["PATH"] = f"{Path(os.path.realpath(node)).parent}:{env['PATH']}"
        line = sandbox.command_line(
            [client, *arguments],
            Path(workspace) / "project",
            read=[
                *(path for path in dict.fromkeys(map(str, read)) if not path.startswith("/usr/")),
                *([] if writes else [workspace]),
            ],
            # A reviewer can write its answer and nothing in the project.
            write=[workspace, home] if writes else [Path(workspace) / "out", home],
            network=True,
        )
        return line, env

    def act_env(self, home):
        return {}


def install_roots(binary):
    """The folder to expose so a client installed outside /usr can start."""
    parts = binary.parts
    if "node_modules" in parts:
        # Down to the outermost node_modules, because a client's platform package sits beside it.
        return [Path(*parts[: parts.index("node_modules") + 1])]
    root = binary.parent.parent
    # A client in somebody's ~/bin, ~/.local/bin or ~/.codex/bin must not open their home or a folder that holds sign-ins.
    home = Path(os.path.realpath(Path.home()))
    homes = {home, Path("/root"), *(Path(*parts[:3]) for top in ("home", "Users") if parts[1:2] == (top,))}
    private = root in homes or root in home.parents or root.parent in homes and root.name.startswith(".")
    if binary.parent.name == "bin" and len(parts) > 3 and not private:
        return [root]
    return [binary]


def resolver_file():
    """Where /etc/resolv.conf leads outside /etc, as with systemd-resolved. Without it no name can be looked up."""
    target = os.path.realpath("/etc/resolv.conf")
    return [target] if os.path.isfile(target) and not target.startswith("/etc/") else []


def certificate_files(env):
    names = ("SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "CODEX_CA_CERTIFICATE")
    return [env[name] for name in names if env.get(name) and Path(env[name]).exists()]


# Documented message types. Those after the first four only say how things are going.
CLAUDE_EVENTS = (
    *("assistant", "user", "system", "result", "rate_limit_event", "stream_event", "tool_progress"),
    *("tool_use_summary", "auth_status", "prompt_suggestion"),
)


def failed_calls(raw):
    """The ids of the tool calls that Claude Code answered with an error."""
    found = set()
    for event in raw:
        message = event.get("message") if event.get("type") == "user" else None
        blocks = message.get("content") if isinstance(message, dict) else None
        for block in blocks if isinstance(blocks, list) else ():
            if block.get("type") == "tool_result" and block.get("is_error"):
                found.add(block.get("tool_use_id"))
    return found


class Claude(Provider):
    name = "claude"
    variable = "CLAUDE_BIN"
    default = "claude"
    key = "ANTHROPIC_API_KEY"
    skills_folder = ".claude/skills"
    observes_first_skill = True
    limits_spending = True

    def tool_checks(self, profile, key, known):
        if profile == readiness.LOOK:
            # A read-only run has no shell, so there is no tool sandbox to try.
            blocked = harness.BLOCKED_TOOLS == self.simulate_command("", None)[-len(harness.BLOCKED_TOOLS) :]
            return [
                readiness.Check("no-tools", "passed" if blocked else "failed", "tools that write, run or fetch are off")
            ]
        socat = readiness.Check(
            "socat", "passed" if shutil.which("socat") else "missing", "socat, which its sandbox needs"
        )
        nested = sandbox.nesting()
        box = self.settings(Path("/home"), Path("/workspace"))["sandbox"]
        closed = box["enabled"] and box["failIfUnavailable"] and not box["allowUnsandboxedCommands"]
        shown = known.get("tool-sandbox") == "passed"
        detail = (
            "a smoke check showed it" if shown else "Claude Code's own tool sandbox can't be seen without a model call"
        )
        return [
            socat,
            readiness.Check(
                "nested-sandbox", "failed" if nested else "passed", nested or "its sandbox can start in ours"
            ),
            readiness.Check("fail-closed-settings", "passed" if closed else "failed"),
            readiness.Check("tool-sandbox", "passed" if shown else "unverified", detail),
        ]

    def simulate_command(self, prompt, model):
        command = harness.claude_command(prompt, model)
        return [self.path(), *command[1:]]

    def first_pick(self, query, project, model=None, timeout=120):
        """The skill a run loads first, or None. The run is stopped at its first tool call, which decides."""
        ready = self.readiness(readiness.LOOK)
        if ready.problem:
            raise harness.RunError(f"nothing was started: {ready.problem}")
        with tempfile.TemporaryDirectory(prefix=f"{harness.NEUTRAL}home-") as home:
            command, env = self.simulate_command(query, model), self.simulate_env(home)
            done = harness.stream(command, project, timeout, env, stop_when=harness.calls_tool)
        try:
            done = self.cleaned(done)
            events = harness.claude_events(done, timeout)
            if done.garbled or not all(map(shaped, events)):
                raise harness.RunError("some of the client's output can't be read, so nobody can tell what came first")
            return harness.first_skill(events)
        except harness.RunError as error:
            raise harness.RunError(taskkit.redact(str(error), self.secrets())) from None

    def settings_text(self, profile, home, workspace):
        if profile == readiness.LOOK:
            return json.dumps(self.simulate_command("", None)[1:])
        return json.dumps(self.settings(home, workspace), sort_keys=True)

    def settings(self, home, workspace):
        """Settings for one run: Bash in Claude Code's sandbox with no network, files kept to the workspace."""
        skills = str(home / self.skills_folder)
        # A proxy's address can hold a sign-in, so tools see neither it nor any key.
        hidden = [
            *environment.SIGN_INS["claude"],
            *(name for name in environment.PROXIES if not name.lower().startswith("no_")),
        ]
        return {
            "permissions": {
                "blockReadsOutsideWorkingDirectories": True,
                "additionalDirectories": [str(workspace), skills],
                "allow": ["Read", "Edit", "Write", "Bash", "Skill", "Agent", "SendMessage", "TaskStop"],
                "deny": ["WebFetch", "WebSearch", f"Edit(/{skills}/**)"],
            },
            "sandbox": {
                "enabled": True,
                "failIfUnavailable": True,
                "allowUnsandboxedCommands": False,
                "autoAllowBashIfSandboxed": True,
                "network": {"allowedDomains": [], "strictAllowlist": True},
                "filesystem": {"allowWrite": [str(workspace)], "allowRead": [skills]},
                "credentials": {"envVars": [{"name": name, "mode": "deny"} for name in hidden]},
            },
        }

    def configure(self, home, workspace):
        folder = home / ".claude"
        folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.settings(home, workspace), indent=2)
        (folder / "settings.json").write_text(text, encoding="utf-8")

    def act_arguments(self, prompt, model, effort, budget, session=None, lasting=False, helpers=True):
        command = ["-p", prompt, "--output-format", "stream-json", "--verbose", "--forward-subagent-text"]
        command += ["--strict-mcp-config", "--setting-sources", "user", "--permission-mode", "dontAsk"]
        command += [] if lasting else ["--no-session-persistence"]
        command += ["--resume", session] if session else []
        command += [] if helpers else ["--disallowedTools=Agent,SendMessage"]
        for flag, value in (("--model", model), ("--effort", effort), ("--max-budget-usd", budget)):
            command += [flag, str(value)] if value else []
        return command

    def parse(self, done):
        events, unsupported = self.normalize(done.events)
        seen = {
            "events": events,
            "gaps": (f"{unsupported} events of an unknown kind",) if unsupported else (),
            "unsupported": unsupported,
            "usage": self.usage(done.events),
            "model": self.model(done.events),
            "session": self.start(done.events).get("session_id"),
            "listed": self.start(done.events).get("skills"),
        }
        try:
            harness.claude_events(done, "the allowed")
        except harness.RunError as error:
            text = str(error)
            if done.timed_out:
                retries = sum(event.get("subtype") == "api_retry" for event in done.events)
                silent = retries and not any(event.get("type") == "assistant" for event in done.events)
                why = f". The model never answered, after {retries} retries" if silent else ""
                return failure("timeout", f"the run reached its time limit{why}", **seen)
            kind = classify(text)
            if not any(event.get("type") == "result" for event in done.events):
                kind = classify(done.detail) if done.detail else "truncated"
                kind = "truncated" if kind == "client-error" and done.events else kind
            return failure(kind, text, **seen)
        text, skills = harness.final_result(done.events)
        return Outcome("completed", text=text, skills=skills, **seen)

    def normalize(self, raw):
        """The stream as events of one shape. ledger.py describes those about helpers."""
        helpers = ClaudeHelpers()
        events, unsupported = [], 0
        refused = failed_calls(raw)
        for event in raw:
            if event.get("type") not in CLAUDE_EVENTS:
                unsupported += 1
            actor = event.get("parent_tool_use_id") or "lead"
            made = helpers.read(event, actor)
            for block in harness.content(event):
                if block.get("type") != "tool_use":
                    continue
                name, given = block.get("name"), block.get("input") or {}
                skill = harness.skill_of_tool_use(block)
                if skill:
                    how, source = harness.skill_source(block)
                    item = {"kind": "skill", "detail": skill, "via": how, "source": source}
                    if block.get("id") in refused:
                        item["outcome"] = "failed"
                elif name == "Bash":
                    item = {"kind": "command", "detail": str(given.get("command", ""))}
                elif name in ("Edit", "Write", "NotebookEdit"):
                    item = {"kind": "edit", "detail": str(given.get("file_path") or given.get("notebook_path"))}
                elif name == "Read":
                    item = {"kind": "read", "detail": str(given.get("file_path", ""))}
                elif name in ("Agent", "Task"):
                    title = {"name": given["name"]} if isinstance(given.get("name"), str) else {}
                    item = helpers.started(block, {"kind": "agent", "detail": str(given.get("prompt", "")), **title})
                elif name == "SendMessage":
                    message = given.get("message")
                    text = message if isinstance(message, str) else json.dumps(message)
                    item = helpers.started(block, {"kind": "agent-resume", "to": str(given.get("to")), "detail": text})
                else:
                    item = {"kind": "tool", "detail": str(name)}
                item["actor"] = actor
                made.append(item)  # The same object, because later events say more about a call that started a helper.
            for item in made:
                if event.get(OBSERVED) is not None and item["kind"].startswith("agent"):
                    item["refs"] = event[OBSERVED]
            events += made
        return events, unsupported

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


class ClaudeHelpers:
    """Follows Claude Code's subagents through the documented parts of its stream.

    An Agent call returns `tool_use_result`: "completed" with the agent's ID and report, or
    "async_launched", which only says that it is running. `task_started` ties a call to an agent ID
    and `task_notification` ends a background run. A SendMessage call that picks a finished agent
    up again gets a `task_started` of its own, with the same agent ID. An agent's messages keep the
    ID of the call that first started it.
    """

    def __init__(self):
        self.calls = {}  # Each Agent or SendMessage call's own event, by the call's ID.
        self.agents = {}  # The latest call that started or picked up each agent.
        self.others = set()  # Tasks that are no agents, such as a command in the background.
        self.said = {}  # The last text of each actor, which is its report when it ran in the background.

    def started(self, block, item):
        item = {**item, "id": block.get("id")}
        self.calls[block.get("id")] = item
        return item

    def identify(self, call, agent):
        """Tie a call to an agent ID. The client saying two different things is kept as a conflict."""
        item = self.calls.get(call)
        if item is None or not agent:
            return
        if item.setdefault("agent", agent) != agent:
            item["conflict"] = f"{item['agent']} and {agent}"
        self.agents[agent] = call

    def end(self, call, outcome, source, agent=None, result=None):
        end = {"actor": "lead", "kind": "agent-end", "id": call, "outcome": outcome, "source": source}
        return {**end, **({"agent": agent} if agent else {}), "result": (result or "")[:20_000]}

    def read(self, event, actor):
        """The events about helpers that this one stands for."""
        for block in harness.content(event):
            if block.get("type") == "text" and block.get("text"):
                self.said[actor] = str(block["text"])
        if actor != "lead" and event.get("agent_id"):
            first = self.calls.get(actor, {})
            if first.setdefault("agent", event["agent_id"]) != event["agent_id"]:
                first["conflict"] = f"{first['agent']} and {event['agent_id']}"
        if event.get("type") == "system" and event.get("subtype") in ("task_started", "task_notification"):
            return self.task(event)
        if event.get("type") != "user":
            return []
        blocks = (event.get("message") or {}).get("content")
        blocks = [block for block in blocks if isinstance(block, dict)] if isinstance(blocks, list) else []
        results = [block for block in blocks if block.get("type") == "tool_result"]
        return [item for block in results for item in self.returned(block, event)]

    def task(self, event):
        task, call = event.get("task_id"), event.get("tool_use_id")
        if event["subtype"] == "task_started":
            if event.get("ambient") or event.get("task_type") not in (None, "local_agent", "remote_agent"):
                self.others.add(task)
            elif call in self.calls:
                self.identify(call, task)
                self.calls[call]["started"] = True
            else:
                # Started by something this doesn't follow. It still ran.
                return [{"actor": "unknown", **self.started({"id": call or task}, self.stray(event)), "agent": task}]
            return []
        if task in self.others:
            return []
        call = call if call in self.calls else self.agents.get(task, call or task)
        first = next((name for name, item in self.calls.items() if item.get("agent") == task), call)
        outcome = event.get("status") if event.get("status") in ("completed", "failed", "stopped") else "unclear"
        return [self.end(call, outcome, "notification", task, self.said.get(first) or event.get("summary"))]

    def stray(self, event):
        return {"kind": "agent", "detail": str(event.get("prompt") or event.get("description") or "")}

    def returned(self, block, event):
        call = block.get("tool_use_id")
        item = self.calls.get(call)
        if item is None:
            return []
        given = event.get("tool_use_result") if isinstance(event.get("tool_use_result"), dict) else {}
        agent, status = given.get("agentId"), given.get("status")
        text = block.get("content")
        if isinstance(text, list):
            text = "\n".join(str(part.get("text", "")) for part in text if isinstance(part, dict))
        self.identify(call, agent)
        if block.get("is_error"):
            # Without an ID or a start it never ran. Otherwise it ran and failed.
            ran = item.get("agent") and (item["kind"] == "agent" or item.get("started"))
            return [self.end(call, "failed" if ran else "not-started", "result", item.get("agent"), str(text or ""))]
        if item["kind"] == "agent-resume":
            return []  # The message was delivered. Whether the agent went on shows in its own events.
        if status in ("async_launched", "remote_launched"):
            return [{"actor": "lead", "kind": "agent-launched", "id": call, **({"agent": agent} if agent else {})}]
        # Only a structured "completed" says that the agent finished. Anything else could be an acknowledgement.
        return [self.end(call, "completed" if status == "completed" else "unclear", "result", agent, str(text or ""))]


# Codex's documented item types: the ones that did something, and the ones that only say something.
CODEX_ITEMS = {"command_execution": "command", "file_change": "edit", "mcp_tool_call": "tool", "web_search": "tool"}
CODEX_ENDS = {"completed": "completed", "errored": "failed", "interrupted": "stopped", "shutdown": "stopped"}
CODEX_QUIET = ("agent_message", "reasoning", "todo_list", "error")


CODEX_CANNOT = MappingProxyType(
    {
        "helpers": "its output names each helper and its state, but not a helper's own commands and edits, so nobody "
        "can tell who wrote what"
    }
)


class Codex(Provider):
    name = "codex"
    unsupported = CODEX_CANNOT
    checks_sandbox_offline = True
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
        """The same as for any client. Without a key, only the person's own Codex folder can sign in."""
        env = super().simulate_env(home)
        if self.secret:
            return {**env, "CODEX_HOME": str(home)}
        return {**env, "HOME": str(home), "CODEX_HOME": env.get("CODEX_HOME") or str(Path.home() / ".codex")}

    def settings_text(self, profile, home, workspace):
        if profile == readiness.LOOK:
            return json.dumps(self.read_only())
        return self.settings(home, workspace)

    def settings(self, home, workspace):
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
        return "\n".join(lines) + "\n"

    def configure(self, home, workspace):
        folder = home / ".codex"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.toml").write_text(self.settings(home, workspace), encoding="utf-8")

    def act_env(self, home):
        return {"CODEX_HOME": str(home / ".codex")}

    def tool_checks(self, profile, key, known):
        """Run a harmless script in Codex's sandbox with the settings of a real run. No model is involved."""
        checked = Codex(self.binary, secret=readiness.DUMMY)

        def prepare(arguments, workspace, home):
            project = str(workspace / "project")
            if profile == readiness.LOOK:
                line = [self.path(), "sandbox", "-P", "look", "-C", project, *self.read_only(), "--", *arguments]
                folder = home / ".codex"
                folder.mkdir()
                return line, {**environment.offline(home), "CODEX_HOME": str(folder), self.key: readiness.DUMMY}
            (home / self.skills_folder).mkdir(parents=True)
            return checked.confine(["sandbox", "-P", "eval", "-C", project, "--", *arguments], workspace, home)

        return readiness.once(key, lambda: readiness.try_tools(profile, prepare))

    def act_arguments(self, prompt, model, effort, budget, session=None, lasting=False, helpers=True):
        command = ["exec", *(["resume"] if session else []), "--json", "--ignore-rules", "--skip-git-repo-check"]
        command += ["--strict-config", *([] if lasting else ["--ephemeral"])]
        # A resumed thread keeps the choice it started with.
        command += [] if session else ["--subagents" if helpers else "--no-subagents"]
        command += ["--model", model] if model else []
        command += ["-c", f"model_reasoning_effort={json.dumps(effort)}"] if effort else []
        return [*command, "--", *([session] if session else []), prompt]

    def parse(self, done):
        texts, events, unsupported, usage, ended, error, session = [], [], 0, None, False, None, None
        helpers = CodexHelpers()
        for event in done.events:
            kind = event.get("type")
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if kind == "thread.started":
                session = session or event.get("thread_id")
            elif kind == "item.completed" and item.get("type") == "agent_message":
                texts.append(str(item.get("text", "")))
            elif kind == "item.completed" and item.get("type") in CODEX_ITEMS:
                events.extend(self.normalize(item))
            elif kind == "item.completed" and item.get("type") == "collab_tool_call":
                events.extend(helpers.read(item, event.get(OBSERVED)))
            elif kind == "item.completed" and item.get("type") not in CODEX_QUIET:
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
            elif kind not in ("turn.started", "item.started", "item.updated", "item.completed"):
                unsupported += 1
        # Codex reports no model or skill selection in this stream, so both stay unknown.
        gaps = [f"{unsupported} events of an unknown kind"] if unsupported else []
        gaps += ["Codex doesn't report what its helpers did"] if helpers.known else []
        seen = {
            "events": events,
            "gaps": tuple(gaps),
            "unsupported": unsupported,
            "usage": usage,
            "session": session,
        }
        if done.timed_out and not ended:
            return failure("timeout", "the run reached its time limit", **seen)
        if not ended:
            text = error or done.detail or "no result"
            kind = classify(text) if error or not done.events else "truncated"
            return failure(kind, f"codex exited {done.returncode}: {text}", **seen)
        if done.returncode and not done.timed_out:
            text = error or done.detail
            return failure(classify(text), f"codex exited {done.returncode}: {text}", **seen)
        return Outcome("completed", text=texts[-1] if texts else "", **seen)

    def normalize(self, item):
        kind = CODEX_ITEMS[item["type"]]
        if kind == "command":
            return [{"actor": "lead", "kind": kind, "detail": str(item.get("command", ""))}]
        if kind == "edit":
            changes = item.get("changes") if isinstance(item.get("changes"), list) else []
            paths = [str(change.get("path")) for change in changes if isinstance(change, dict)]
            return [{"actor": "lead", "kind": kind, "detail": path} for path in paths]
        return [{"actor": "lead", "kind": kind, "detail": str(item.get("tool") or item["type"])}]


class CodexHelpers:
    """Reads Codex's `collab_tool_call` items, by the types that @openai/codex-sdk 0.179.0 publishes.

    They name each agent and its state. They don't show an agent's own commands and edits, so a
    record that has them is never complete.
    """

    def __init__(self):
        self.known, self.running = set(), {}

    def read(self, item, refs=None):
        tool, call, events = item.get("tool"), item.get("id"), []
        names = item.get("receiver_thread_ids") if isinstance(item.get("receiver_thread_ids"), list) else []
        states = item.get("agents_states") if isinstance(item.get("agents_states"), dict) else {}
        event = {"actor": "lead", "id": call, "detail": str(item.get("prompt") or "")}
        failed = item.get("status") != "completed"
        if tool == "spawn_agent":
            self.known.add(call)
            events += [{**event, "kind": "agent", "agent": name} for name in names[:1]] or [{**event, "kind": "agent"}]
            if failed:
                outcome = "failed" if names else "not-started"
                events.append(
                    {"actor": "lead", "kind": "agent-end", "id": call, "outcome": outcome, "source": "result"}
                )
            else:
                self.running.update({name: call for name in names[:1]})
        elif tool in ("followup_task", "send_input") and names and names[0] in self.running:
            events.append({**event, "kind": "agent-resume", "to": names[0], "agent": names[0], "started": False})
        elif tool in ("followup_task", "send_input") and names:
            self.known.add(call)
            events.append({**event, "kind": "agent-resume", "to": names[0], "agent": names[0], "started": not failed})
            self.running.update({} if failed else {names[0]: call})
        for name, state in states.items():
            state = state if isinstance(state, dict) else {}
            if state.get("status") in CODEX_ENDS and name in self.running:
                end = {"actor": "lead", "kind": "agent-end", "id": self.running.pop(name), "agent": name}
                result = str(state.get("message") or "")[:20_000]
                events.append({**end, "outcome": CODEX_ENDS[state["status"]], "source": "state", "result": result})
        return [{**made, **({"refs": refs} if refs is not None else {})} for made in events]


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
