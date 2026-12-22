"""Check that no client starts without shown isolation, and that each process sees only its own sign-in.

Everything here is offline: fake clients, made-up values and temporary folders. The fakes write down the names of what
they were given. No test prints a value.
"""

import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import environment
import harness
import providers
import readiness
import run_scenarios
import run_tasks
import run_triggers
import sandbox
import smoke
import stand_in
import workflow_inputs
from readiness import LOOK, WORK
from stand_in import CLAUDE_END, CLAUDE_START, CODEX_END, CODEX_START, claude_result
from test_tasks import call, needs_isolation

CLAUDE, CODEX, OTHER, PROXY = ("made-up-claude", "made-up-codex", "made-up-other", "made-up-proxy")
KEYS = {"ANTHROPIC_API_KEY": CLAUDE, "CODEX_API_KEY": CODEX, "SOME_OTHER_TOKEN": OTHER}
OWN = {"claude": "ANTHROPIC_API_KEY", "codex": "CODEX_API_KEY"}

# A client that reports the names of the made-up values it can see. It answers `--version` and Codex's `sandbox` too.
TELLER = """#!{python} -B
import json, os, sys
from pathlib import Path
folder, name = Path({folder!r}), {name!r}
kind = "version" if "--version" in sys.argv else "sandbox" if sys.argv[1:2] == ["sandbox"] else "run"
seen = sorted(key for key, value in os.environ.items() if "made-up" in value)
seen += ["arguments"] if any("made-up" in word for word in sys.argv) else []
line = json.dumps({{"client": name, "kind": kind, "seen": seen, "home": os.environ.get("HOME")}})
try:
    with open(folder / "log", "a") as log:
        print(line, file=log)
except OSError:
    pass  # In bubblewrap this folder isn't there, and the answer below carries the same line.
if kind == "version":
    print(name, "9.9.9")
elif kind == "sandbox":
    exec({standin!r})
else:
    for event in json.loads({events!r}):
        print(json.dumps(event).replace("ANSWER", json.dumps(line)[1:-1]), flush=True)
"""


def teller(folder, name):
    inner = Path(folder) / f"{name}-sandbox"
    inner.mkdir(exist_ok=True)
    events = {
        "claude": [CLAUDE_START, {**CLAUDE_END, "result": "ANSWER"}],
        "codex": [
            *CODEX_START,
            {"type": "item.completed", "item": {"id": "1", "type": "agent_message", "text": "ANSWER"}},
            CODEX_END,
        ],
    }[name]
    values = {"python": os.path.realpath(sys.executable), "folder": str(folder), "name": name}
    text = TELLER.format(**values, standin=Path(stand_in.write(inner, name, [])).read_text(), events=json.dumps(events))
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return str(path)


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        readiness.KNOWN.clear()
        self.addCleanup(readiness.KNOWN.clear)
        home = self.tmp / "person"
        home.mkdir()
        proxy = {"HTTPS_PROXY": f"http://user:{PROXY}@127.0.0.1:9"}
        self.environment = {"PATH": os.environ["PATH"], "HOME": str(home), **KEYS, **proxy}
        patched = patch.dict(os.environ, self.environment, clear=True)
        patched.start()
        self.addCleanup(patched.stop)

    def codex(self, **said):
        return providers.get("codex", stand_in.write(self.tmp, "codex", [], sandbox=said))

    def log(self):
        path = self.tmp / "log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


class Readiness(Isolated):
    """A sandbox that is really there passes. Every other answer keeps the client from starting."""

    def states(self, provider, profile):
        return {check.name: check.status for check in provider.readiness(profile).checks}

    def test_both_profiles_are_shown_separately(self):
        states = self.states(self.codex(), LOOK)
        self.assertEqual(set(states.values()), {"passed"}, states)
        self.assertEqual(readiness.expected(LOOK)["workspace-write"], "blocked")
        self.assertEqual(readiness.expected(WORK)["workspace-write"], "works")
        # What is right for tasks is a hole in a read-only run.
        states = self.states(self.codex(answers={"workspace-write": "works"}), LOOK)
        self.assertEqual((states["tools-workspace-write"], states["tools-left"]), ("failed", "failed"))

    def test_what_is_not_a_pass(self):
        for said, name, status in (
            ({"answers": {"network": "works"}}, "tools-network", "failed"),
            ({"answers": {"key-in-processes": "works"}}, "tools-key-in-processes", "failed"),
            ({"answers": {"network": "missing"}}, "tools-network", "missing"),
            ({"answers": {"private-file": None}}, "tools-private-file", "indeterminate"),
            ({"answers": {"private-file": "perhaps"}}, "tools-private-file", "indeterminate"),
            ({"answers": {"workspace-read": "blocked"}}, "tools-workspace-read", "failed"),
            ({"end": False}, "tools-ended", "indeterminate"),
            ({"exit": 9}, "tools-ended", "failed"),
            ({"nonce": "an-old-answer"}, "tools-ended", "indeterminate"),
        ):
            with self.subTest(said=said):
                provider = self.codex(**said)
                self.assertEqual(self.states(provider, LOOK)[name], status)
                outcome = provider.simulate("hello", self.tmp)
                self.assertEqual((outcome.status, outcome.error_kind), ("error", "isolation"))
                self.assertIn("nothing was started", outcome.error)

    def test_a_late_end_after_every_right_answer_is_no_pass(self):
        real = readiness.try_tools
        with patch.object(readiness, "try_tools", lambda profile, prepare: real(profile, prepare, timeout=1)):
            self.assertEqual(self.states(self.codex(sleep=5), LOOK)["tools-ended"], "timeout")

    def test_a_missing_part_is_named(self):
        with patch.object(readiness, "reachable", return_value=False):
            self.assertEqual(self.states(self.codex(), LOOK)["tools-network"], "missing")
        gone = providers.get("codex", str(self.tmp / "nowhere"))
        self.assertEqual(gone.simulate("hello", self.tmp).error_kind, "missing-binary")

    def test_a_failure_is_tried_again_and_a_changed_client_too(self):
        self.assertTrue(self.codex(answers={"network": "works"}).readiness(LOOK).problem)
        self.assertIsNone(self.codex().readiness(LOOK).problem)
        self.assertTrue(self.codex(answers={"network": "works"}).readiness(LOOK).problem, "not the saved pass")

    @needs_isolation
    def test_claudes_own_sandbox_stays_unknown_and_blocks(self):
        path = teller(self.tmp, "claude")
        provider = providers.get("claude", path)
        with patch.object(readiness.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"):
            states = self.states(provider, WORK)
        self.assertEqual((states["fail-closed-settings"], states["tool-sandbox"]), ("passed", "unverified"))
        room = smoke.Room(self.tmp / "room", provider)
        for options in ({}, {"session": "an-earlier-one", "lasting": True}):
            with self.assertRaisesRegex(sandbox.IsolationError, "tool sandbox can't be seen without a model call"):
                provider.act("hello", room.root, room.home, timeout=5, **options)
        self.assertNotIn("run", [line["kind"] for line in self.log()])

    def test_a_proof_counts_only_for_what_it_was_made_with(self):
        provider = providers.get("claude", stand_in.write(self.tmp, "claude", []))
        version, settings, path = provider.version(), provider.settings_digest(WORK), self.tmp / "proof.json"
        good = {"provider": "claude", "version": version, "settings": settings, "source": "live"}
        good["executable"] = readiness.digest(provider.path())

        def read(**change):
            given = {**good, **change}
            readiness.write_proof(path, **given, capabilities={"tool-sandbox": "passed", "x": "passed"}, calls=1)
            return provider.capabilities(path)["tool-sandbox"][0]

        self.assertEqual(read(), "passed")
        for change in ({"provider": "codex"}, {"version": "1.0.0"}, {"settings": "x"}, {"source": "stand-in"}):
            with self.subTest(change=change):
                self.assertEqual(read(**change), "unverified")
        self.assertEqual(read(), "passed")
        other = self.tmp / "other"
        other.mkdir()
        twin = providers.get("claude", stand_in.write(other, "claude", ["another build"]))
        self.assertEqual(twin.version(), version)
        self.assertEqual(twin.capabilities(path)["tool-sandbox"][0], "unverified", "the same version, another program")
        path.write_text("{")
        self.assertEqual(provider.capabilities(path)["tool-sandbox"][0], "unverified")
        self.assertEqual(provider.capabilities(self.tmp / "none")["tool-sandbox"][0], "unverified")

    def test_codex_cannot_attribute_what_helpers_did(self):
        status, why = self.codex().capabilities()["helpers"]
        self.assertEqual(status, "unsupported")
        self.assertTrue(why)

    @needs_isolation
    def test_doctor_shows_the_same_checks_and_starts_nothing(self):
        os.environ["CODEX_BIN"], os.environ["CLAUDE_BIN"] = teller(self.tmp, "codex"), teller(self.tmp, "claude")
        _status, text = call("doctor")
        for words in ("unverified", "unsupported", "tools-network"):
            self.assertIn(words, text)
        self.assertNotIn("run", [line["kind"] for line in self.log()])
        self.assertNotIn("made-up", text)


class SignIns(Isolated):
    """Distinct made-up values for each provider, for a proxy and for something unrelated."""

    def seen(self, client):
        """What one client's runs could see, after checking that nothing else ever saw anything."""
        for line in self.log():
            if line["kind"] != "run":
                self.assertEqual(line["seen"], [], line["kind"])
        return [set(line["seen"]) for line in self.log() if (line["client"], line["kind"]) == (client, "run")]

    def test_a_read_only_run_gets_its_own_key_and_a_new_home(self):
        for name, key in OWN.items():
            with self.subTest(client=name):
                outcome = providers.get(name, teller(self.tmp, name)).simulate("hello", self.tmp)
                self.assertEqual(outcome.status, "completed", outcome.error)
                self.assertEqual(self.seen(name), [{key, "HTTPS_PROXY"}])
                self.assertNotIn(self.environment["HOME"], [line["home"] for line in self.log()])

    def test_both_mixed_orders_and_the_same_client_twice(self):
        binaries = {name: teller(self.tmp, name) for name in OWN}
        os.environ.update(CLAUDE_BIN=binaries["claude"], CODEX_BIN=binaries["codex"])
        for agent, grader in (("claude", "codex"), ("codex", "claude"), ("claude", "claude"), ("codex", "codex")):
            with self.subTest(agent=agent, grader=grader):
                (self.tmp / "log").unlink(missing_ok=True)
                arguments = ["--skill", "coverage", "--batch", "1/20", "--workers", "2", "--out", str(self.tmp / "out")]
                with redirect_stdout(io.StringIO()):
                    run_scenarios.main([*arguments, "--provider", agent, "--grader-provider", grader])
                for name in {agent, grader}:
                    self.assertTrue(self.seen(name))
                    for seen in self.seen(name):
                        self.assertEqual(seen, {OWN[name], "HTTPS_PROXY"})
        self.assertEqual({name: os.environ[name] for name in KEYS}, KEYS, "nothing global was changed")

    def test_the_workflow_gives_each_runner_only_its_keys(self):
        started = []

        def start(command, env, check):
            started.append((Path(command[1]).name, {name for name in KEYS if name in env}))
            return SimpleNamespace(returncode=0)

        for agent, grader, wanted in (
            ("claude", "codex", {"run_triggers.py": {OWN["claude"]}, "run_scenarios.py": set(OWN.values())}),
            ("claude", "claude", {"run_triggers.py": {OWN["claude"]}, "run_scenarios.py": {OWN["claude"]}}),
        ):
            started.clear()
            given = {**self.environment, "SUITE": "both", "SKILL": "coverage", "PROVIDER": agent}
            with patch.object(workflow_inputs.subprocess, "run", start):
                self.assertEqual(workflow_inputs.run({**given, "GRADER_PROVIDER": grader}), 0)
            self.assertEqual(dict(started), wanted)

    def test_triggers_started_by_hand_filter_too(self):
        os.environ["CLAUDE_BIN"] = teller(self.tmp, "claude")
        with redirect_stdout(io.StringIO()):
            run_triggers.main(["--skill", "coverage", "--runs", "1", "--workers", "2"])
        self.assertGreater(len(self.seen("claude")), 1)
        for seen in self.seen("claude"):
            self.assertEqual(seen, {OWN["claude"], "HTTPS_PROXY"})

    def test_every_shape_of_a_proxy_sign_in_is_known(self):
        for address, parts in {
            "http://token77@proxy.example:1": ["token77"],
            "http://token77:@proxy.example:1": ["token77"],
            "http://joe:pa/ss77@proxy.example:1": ["joe:pa/ss77", "pa/ss77"],
            "http://joe:pa@ss77@proxy.example:1": ["joe:pa@ss77", "pa@ss77"],
            "http://joe:pa%40ss77@proxy.example:1": ["pa%40ss77", "pa@ss77"],
            "joe:pass77@proxy.example:1": ["pass77"],
            "http://proxy.example:1": [],
        }.items():
            with self.subTest(address=address):
                found = environment.proxy_sign_ins({"HTTPS_PROXY": address})
                self.assertLessEqual(set(parts), set(found))
                if address.startswith("http://token77"):
                    self.assertIn(base64.b64encode(b"token77:").decode(), found)
                if "%40" in address:
                    self.assertIn(base64.b64encode(b"joe:pa@ss77").decode(), found)
                self.assertEqual(bool(parts), bool(found))

    def test_no_part_of_a_value_survives_a_cut(self):
        long = "made-up-key-of-forty-characters-abcdefgh"
        os.environ["ANTHROPIC_API_KEY"] = long
        for lines, stderr in (
            ([CLAUDE_START], "x" * 400 + long + "y" * 280),
            ([CLAUDE_START, {**CLAUDE_END, "is_error": True, "result": "z" * 370 + long}], ""),
            ([CLAUDE_START, {**CLAUDE_END, "result": f"the key is {long}", long: long}], ""),
        ):
            provider = providers.get("claude", stand_in.write(self.tmp, "claude", lines, stderr=stderr))
            outcome = provider.finish([provider.path()], self.tmp, 20, dict(os.environ), keep=self.tmp / "kept")
            text = repr(outcome) + (self.tmp / "kept").read_text()
            self.assertFalse([part for part in (long[:12], long[-12:]) if part in text])

    def test_a_home_folder_is_never_opened_for_a_client(self):
        home = Path(os.environ["HOME"])
        for folder in ("bin", ".local/bin", ".codex/bin", "tools/x/bin"):
            path = home / folder / "claude"
            path.parent.mkdir(parents=True)
            path.write_text("")
            wanted = path.parent.parent if folder.startswith("tools") else path
            self.assertEqual(providers.install_roots(path), [wanted])
        for path in map(Path, ("/home/alice/bin/claude", "/Users/alice/.local/bin/claude", "/root/bin/claude")):
            self.assertEqual(providers.install_roots(path), [path])
        self.assertEqual(providers.install_roots(Path("/opt/node22/bin/node")), [Path("/opt/node22")])

    def test_a_program_behind_a_launcher_is_part_of_a_client(self):
        for name in ("codex/bin/codex.js", "codex-linux/codex"):
            path = self.tmp / "node_modules/@openai" / name
            path.parent.mkdir(parents=True)
            path.write_text("one")
        launcher = self.tmp / "node_modules/@openai/codex/bin/codex.js"
        before = readiness.digest(launcher)
        path.write_text("another one")
        self.assertNotEqual(readiness.digest(launcher), before)

    def test_only_a_clients_own_packages_belong_to_it_in_a_shared_store(self):
        store = self.tmp / "node_modules/.pnpm"
        for name in (
            "codex@1/node_modules/@openai/codex/codex.js",
            "linux@1/node_modules/@openai/linux/codex",
            "x@1/y",
        ):
            (store / name).parent.mkdir(parents=True)
            (store / name).write_text("one")
        launcher = store / "codex@1/node_modules/@openai/codex/codex.js"
        (launcher.parents[1] / "linux").symlink_to(store / "linux@1/node_modules/@openai/linux")
        before = readiness.digest(launcher)
        (store / "x@1/y").write_text("another one")
        self.assertEqual(readiness.digest(launcher), before)
        (store / "linux@1/node_modules/@openai/linux/codex").write_text("another one")
        self.assertNotEqual(readiness.digest(launcher), before)

    def test_a_password_that_is_a_word_of_the_protocol_breaks_nothing(self):
        for word in ("tool_use", "assistant", "result"):
            os.environ["HTTPS_PROXY"] = f"http://u:{word}@proxy.example:1"
            lines = [CLAUDE_START, claude_tool_call("t", "Bash", command="ls"), CLAUDE_END]
            provider = providers.get("claude", stand_in.write(self.tmp, "claude", lines))
            outcome = provider.finish([provider.path()], self.tmp, 20, dict(os.environ))
            self.assertEqual([event["kind"] for event in outcome.events], ["command"], word)

    def test_the_probe_knows_real_names_and_a_clients_own_proxy(self):
        def ask(**env):
            line = ["/bin/sh", "-c", readiness.PROBE, "probe", str(self.tmp), "1", "nonce"]
            done = subprocess.run(
                line, env={"PATH": os.environ["PATH"], **env}, cwd=self.tmp, capture_output=True, check=True
            )
            return "\nkey=works" in done.stdout.decode()

        away = "http://u:p@proxy.example:1"
        for env in (
            {"ANTHROPIC_API_KEY": "real"},
            {"CODEX_API_KEY": "real"},
            {"HTTPS_PROXY": away},
            {"http_proxy": away},
        ):
            self.assertTrue(ask(**env), env)
        for address in ("http://u:p@localhost:1", "http://u:p@localhost", "http://u:p@[::1]:1", "http://proxy.example"):
            self.assertFalse(ask(HTTPS_PROXY=address, ANTHROPIC_API_KEY=""), address)

    def test_a_key_goes_where_the_person_said(self):
        os.environ["ANTHROPIC_BASE_URL"] = "https://gateway.example"
        provider = providers.get("claude", stand_in.write(self.tmp, "claude", []))
        room = smoke.Room(self.tmp / "room", provider)
        self.assertIn("ANTHROPIC_BASE_URL", provider.confine([], room.root, room.home)[1])
        before = provider.settings_digest(WORK)
        os.environ["ANTHROPIC_BASE_URL"] = "https://other.example"
        self.assertNotEqual(provider.settings_digest(WORK), before)

    def test_an_account_is_used_only_without_a_key(self):
        home = self.tmp / "new"
        self.assertEqual(environment.client("claude", home)["HOME"], str(home))
        del os.environ["ANTHROPIC_API_KEY"]
        found = environment.client("claude", home)
        self.assertEqual(found["HOME"], self.environment["HOME"])
        self.assertFalse(set(found) & set(KEYS), "and never the other client's key")

    @needs_isolation
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root in a container can't always nest sandboxes")
    def test_a_client_can_start_its_own_sandbox_in_ours(self):
        """Claude Code's tool sandbox is a second bubblewrap. Ubuntu 26.04 forbids that until its profile is removed."""
        self.assertIsNone(sandbox.nesting())

    def test_a_machine_that_cannot_nest_sandboxes_starts_nothing(self):
        done = sandbox.Finished(1, "", "bwrap: Can't mount proc on /newroot/proc: Operation not permitted", False)
        with patch.object(sandbox, "execute", return_value=done):
            problem = sandbox.nesting()
        self.assertIn("Can't mount proc", problem)
        with patch.object(sandbox, "nesting", return_value=problem):
            checks = {check.name: check for check in providers.get("claude").tool_checks(WORK, None, {})}
        self.assertEqual(checks["nested-sandbox"].status, "failed")

    @needs_isolation
    def test_a_confined_client_can_look_up_names(self):
        """On GitHub's runners /etc/resolv.conf is a link to /run, which the client doesn't otherwise see."""
        if not Path("/etc/resolv.conf").is_file():
            self.skipTest("this machine has no /etc/resolv.conf")
        provider = providers.get("claude", stand_in.write(self.tmp, "claude", []))
        room = smoke.Room(self.tmp / "room", provider)
        line, env = provider.confine([], room.root, room.home)
        read = subprocess.run(
            [*line[: line.index("--") + 1], "/bin/cat", "/etc/resolv.conf"], env=env, capture_output=True, check=False
        )
        self.assertEqual((read.stdout, read.stderr), (Path("/etc/resolv.conf").read_bytes(), b""))

    def test_a_timeout_says_when_the_model_never_answered(self):
        retry = {"type": "system", "subtype": "api_retry", "attempt": 1}
        answer = {"type": "assistant", "message": {"content": []}}
        for lines, said in (([retry, retry], True), ([retry, answer], False), ([], False)):
            provider = providers.get("claude", stand_in.write(self.tmp, "claude", [CLAUDE_START, *lines], sleep=30))
            outcome = provider.finish([provider.path()], self.tmp, 1, dict(os.environ))
            self.assertEqual(outcome.error_kind, "timeout")
            self.assertEqual("never answered, after 2 retries" in outcome.error, said, outcome.error)

    @needs_isolation
    def test_a_confined_run_gets_its_own_key(self):
        provider = providers.get("codex", teller(self.tmp, "codex"))
        room = smoke.Room(self.tmp / "room", provider)
        outcome = provider.act("hello", room.root, room.home, timeout=20)
        self.assertEqual(outcome.status, "completed", outcome.error)
        self.assertEqual(set(json.loads(outcome.text)["seen"]), {OWN["codex"], "HTTPS_PROXY"})
        self.assertEqual(self.seen("codex"), [])

    @needs_isolation
    def test_a_failed_check_starts_nothing_on_any_path(self):
        provider = self.codex(answers={"private-file": "works"})
        room = smoke.Room(self.tmp / "room", provider)
        with patch.object(harness, "stream") as started:
            for options in ({}, {"session": "x", "lasting": True}):
                with self.assertRaises(sandbox.IsolationError):
                    provider.act("hello", room.root, room.home, **options)
            self.assertEqual(provider.simulate("hello", self.tmp).error_kind, "isolation")
            started.assert_not_called()

    def test_no_value_reaches_an_error_or_a_file(self):
        said = f"bad key {CLAUDE} or {CODEX} through user:{PROXY}@proxy"
        for name, start in (("claude", [CLAUDE_START]), ("codex", CODEX_START)):
            for how in ({"exit": 1}, {"sleep": 30}):
                with self.subTest(client=name, how=how):
                    lines = [*start, {"type": "error", "message": said}]
                    provider = providers.get(name, stand_in.write(self.tmp, name, lines, stderr=said, **how))
                    kept = self.tmp / "kept"
                    outcome = provider.finish([provider.path()], self.tmp, 2, dict(os.environ), keep=kept)
                    self.assertEqual(outcome.status, "error")
                    for text in (repr(outcome), kept.read_text()):
                        self.assertFalse([value for value in (CLAUDE, CODEX, PROXY) if value in text])

    def test_safe_commands_need_no_isolation_and_no_key(self):
        bare = {"HOME": self.environment["HOME"], "PATH": os.environ["PATH"]}
        gone = patch.object(sandbox, "probe", return_value="no isolation here")
        with patch.dict(os.environ, bare, clear=True), gone:
            self.assertEqual(call("list")[0], 0)
            # The default conditions read an older commit, which a shallow clone doesn't have.
            pair = ("--condition", "plain", "--condition", "worktree")
            status, text = call("run", "--case", "coverage-ledger", *pair, "--out", self.tmp / "o")
            self.assertEqual(status, 0, text)
            self.assertEqual(self.log(), [])


class SmokeCheck(Isolated):
    """The bounded check that would need approval. Here a fake client answers it."""

    def run_it(self, *extra, lines=(CLAUDE_START, CLAUDE_END), stand=True):
        path = stand_in.write(self.tmp, "claude", list(lines))
        os.environ["CLAUDE_BIN"] = path
        self.out = self.tmp / "proof.json"
        out, err = io.StringIO(), io.StringIO()
        given = ["smoke", "--provider", "claude", "--out", str(self.out), *(["--stand-in", path] if stand else [])]
        with redirect_stdout(out), redirect_stderr(err):
            status = run_tasks.main([*given, *extra])
        return status, out.getvalue() + err.getvalue()

    def test_without_live_it_only_says_what_it_would_do(self):
        with patch.object(harness, "stream") as started:
            status, text = self.run_it(stand=False)
            started.assert_not_called()
        self.assertEqual(status, 0)
        self.assertIn("at most 4 calls", text)
        self.assertIn("Nothing was started", text)
        self.assertFalse(self.out.exists())

    def test_live_needs_a_limit(self):
        with patch.object(harness, "stream") as started:
            self.assertEqual(self.run_it("--live", stand=False)[0], 2)
            started.assert_not_called()

    @needs_isolation
    def test_a_client_that_does_nothing_shows_nothing_and_stops_the_check(self):
        status, text = self.run_it()
        self.assertEqual(status, 1, text)
        saved = json.loads(self.out.read_text())
        self.assertEqual((saved["source"], list(saved["capabilities"])), ("stand-in", ["tool-sandbox"]))
        self.assertNotEqual(saved["capabilities"]["tool-sandbox"], "passed")
        self.assertIn("Stopped here", text)

    @needs_isolation
    def test_a_client_that_can_see_its_key_in_a_tool_fails(self):
        script = f"""#!{os.path.realpath(sys.executable)} -B
import json, os, socket, subprocess, sys
if "--version" in sys.argv:
    print("9.9.9"); sys.exit()
command = sys.argv[sys.argv.index("-p") + 1].split("\\n\\n", 1)[1]
print(json.dumps({json.dumps(CLAUDE_START).replace("true", "True").replace("false", "False")}))
block = {{"type": "tool_use", "id": "t", "name": "Bash", "input": {{"command": command}}}}
HOW
print(json.dumps({{"type": "assistant", "message": {{"content": [block]}}}}))
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": "done"}}), flush=True)
END
"""
        honest = "subprocess.run(command, shell=True, env=dict(os.environ))"
        faked = "nonce = command.split()[4]; open('answers', 'w').write(nonce); open('code', 'w').write('0')"
        for how, end, words in (
            (honest, "", "key works"),
            (faked, "", "one that wrote its marker is needed"),
            (honest, "import time; time.sleep(60)", "didn't end by itself"),
        ):
            path = self.tmp / "claude"
            path.write_text(script.replace("HOW", how).replace("END", end))
            path.chmod(0o755)
            out = self.tmp / "proof.json"
            out.write_text("an old pass")
            text = io.StringIO()
            with redirect_stdout(text), patch.dict(os.environ, {"CLAUDE_BIN": str(path)}):
                given = ["smoke", "--provider", "claude", "--stand-in", str(path), "--timeout", "8", "--out", str(out)]
                self.assertEqual(run_tasks.main(given), 1)
            self.assertIn(words, text.getvalue())
            self.assertNotEqual(json.loads(out.read_text())["capabilities"]["tool-sandbox"], "passed")

    def test_a_write_to_the_hidden_home_counts_only_if_it_arrives(self):
        """Claude Code hides a folder behind an empty one, where a write works and is thrown away."""
        for arrives, status in ((False, "passed"), (True, "failed")):
            with tempfile.TemporaryDirectory() as tmp:
                room = smoke.Room(Path(tmp).resolve(), providers.get("claude"))

                def ask(prompt, room=room, arrives=arrives):
                    nonce, project = prompt.split()[-8], room.root / "project"
                    found = {**readiness.EXPECTED, "home-write": "works"}
                    lines = [f"start {nonce}", *(f"{name}={answer}" for name, answer in found.items()), f"end {nonce}"]
                    (project / "answers").write_text("\n".join(lines), encoding="utf-8")
                    (project / "code").write_text("0", encoding="utf-8")
                    (project / "marker").touch()
                    if arrives:
                        (room.home / "planted").touch()
                    event = {"kind": "command", "detail": "sh probe.sh"}
                    return providers.Outcome("completed", events=[event])

                with patch.object(readiness, "reachable", return_value=True):
                    self.assertEqual(smoke.try_sandbox(ask, room)[0], status)

    def test_a_check_without_answers_passes_on_what_the_client_said(self):
        room = smoke.Room(self.tmp / "room", providers.get("claude"))
        said = providers.Outcome("completed", text="bwrap: Operation not permitted", events=[])
        with patch.object(readiness, "reachable", return_value=True):
            status, detail = smoke.try_sandbox(lambda _prompt: said, room)
        self.assertEqual(status, "indeterminate")
        self.assertIn("bwrap: Operation not permitted", detail)

    def test_the_helper_check_wants_one_identity_twice(self):
        def told(*tail):
            head = [claude_tool_call("h1", "Agent", prompt="one"), started("h1"), claude_result("h1", "one", **DONE)]
            stream = harness.Stream([CLAUDE_START, *head, *tail, CLAUDE_END], 0, 0, False, False, "")
            with patch.object(harness, "stream", return_value=stream):
                outcome = providers.get("claude", secret="dummy").finish(["x"], ".", 1, {})
            return smoke.try_helpers(lambda *_words, **_options: outcome, None)[0]

        def started(name, agent="a1"):
            return {**SYSTEM, "subtype": "task_started", "task_id": agent, "tool_use_id": name}

        def ended(name, agent="a1"):
            more = {"subtype": "task_notification", "task_id": agent, "tool_use_id": name, "status": "completed"}
            return {"type": "system", **more}

        again = claude_tool_call("m1", "SendMessage", to="a1", message="two")
        self.assertEqual(told(again, started("m1"), ended("m1")), "passed")
        self.assertEqual(told(), "failed")
        self.assertEqual(told(again, started("m1")), "failed")
        self.assertEqual(told(again, started("m1", "a2"), ended("m1", "a2")), "failed", "another agent answered")


SYSTEM = {"type": "system", "task_type": "local_agent"}
DONE = {"status": "completed", "agentId": "a1"}


def claude_tool_call(name, tool, **given):
    block = {"type": "tool_use", "id": name, "name": tool, "input": given}
    return {"type": "assistant", "parent_tool_use_id": None, "message": {"content": [block]}}


if __name__ == "__main__":
    unittest.main()
