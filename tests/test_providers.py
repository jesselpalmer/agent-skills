"""Check both client adapters against stand-ins, including every way a run can end badly.

No model is called. These tests show that the adapters read documented output correctly. They
don't show that a real client still prints it, which only a live run can.
"""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "tests")]

import harness
import providers
import sandbox
import stand_in
from stand_in import (
    CLAUDE_END,
    CLAUDE_START,
    CODEX_COMMAND,
    CODEX_EDIT,
    CODEX_END,
    CODEX_START,
    CODEX_TEXT,
    claude_tool,
)

GOOD = {"claude": [CLAUDE_START, CLAUDE_END], "codex": [*CODEX_START, CODEX_TEXT, CODEX_END]}


def claude_error(message):
    return [CLAUDE_START, {"type": "result", "subtype": "success", "is_error": True, "result": message}]


def codex_error(message):
    return [*CODEX_START, {"type": "error", "message": message}, {"type": "turn.failed", "error": {"message": message}}]


ERRORS = {"claude": claude_error, "codex": codex_error}


class Adapters(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def ask(self, name, lines, timeout=20, **config):
        path = stand_in.write(self.tmp, name, lines, **config)
        return providers.get(name, path).simulate("hello", self.tmp, timeout=timeout)

    def test_a_normal_run_reads_the_same_from_both_clients(self):
        for name, lines in GOOD.items():
            with self.subTest(client=name):
                outcome = self.ask(name, lines)
                self.assertEqual((outcome.status, outcome.text), ("completed", "Done."), outcome.error)
                self.assertEqual(outcome.usage["input_tokens"], 100, "input leaves cached tokens out for both")
                self.assertEqual(outcome.usage["cached_input_tokens"], 900)
                self.assertEqual(outcome.usage["output_tokens"], 50)

    def test_what_a_client_does_not_say_stays_unknown(self):
        outcome = self.ask("codex", GOOD["codex"])
        self.assertIsNone(outcome.skills)
        self.assertIsNone(outcome.model)
        self.assertNotIn("cost_usd", outcome.usage)
        outcome = self.ask("claude", [CLAUDE_START, {"type": "result", "subtype": "success", "result": "Hi"}])
        self.assertIsNone(outcome.usage)

    def test_events_have_one_shape(self):
        outcome = self.ask(
            "claude",
            [
                CLAUDE_START,
                claude_tool("Skill", skill="codepail:coverage"),
                claude_tool("Agent", prompt="Review it"),
                claude_tool("Bash", parent="tool-Agent", command="ls"),
                stand_in.claude_result("tool-Agent", "Clean.", status="completed", agentId="a1"),
                claude_tool("Edit", file_path="/a.py"),
                CLAUDE_END,
            ],
        )
        self.assertEqual(
            [event["kind"] for event in outcome.events], ["skill", "agent", "command", "agent-end", "edit"]
        )
        self.assertEqual([event["actor"] for event in outcome.events], ["lead", "lead", "tool-Agent", "lead", "lead"])
        self.assertEqual(outcome.skills, ["coverage"])
        end = outcome.events[3]
        self.assertEqual((end["outcome"], end["agent"], end["result"]), ("completed", "a1", "Clean."))
        outcome = self.ask("codex", [*CODEX_START, CODEX_COMMAND, CODEX_EDIT, CODEX_END])
        self.assertEqual([(e["kind"], e["detail"]) for e in outcome.events], [("command", "ls"), ("edit", "a.py")])

    def test_a_garbled_line_keeps_the_answer_and_drops_the_record(self):
        for name, lines in GOOD.items():
            with self.subTest(client=name):
                outcome = self.ask(name, [lines[0], '{"type": "assist', *lines[1:]])
                self.assertEqual((outcome.status, outcome.text), ("completed", "Done."))
                self.assertFalse(outcome.complete, "an incomplete record must not read as nothing happened")
                self.assertIn("1 unreadable lines", outcome.gaps)

    def test_a_truncated_stream_is_not_a_result(self):
        for name, lines in GOOD.items():
            with self.subTest(client=name):
                outcome = self.ask(name, lines[:-1])
                self.assertEqual((outcome.status, outcome.error_kind), ("error", "truncated"))

    def test_unsupported_events_are_counted(self):
        strange = {"type": "item.completed", "item": {"id": "9", "type": "telepathy"}}
        outcome = self.ask("codex", [*CODEX_START, strange, CODEX_END])
        self.assertEqual(outcome.unsupported, 1)
        self.assertFalse(outcome.complete)
        outcome = self.ask("claude", [CLAUDE_START, {"type": "novelty"}, CLAUDE_END])
        self.assertEqual((outcome.status, outcome.unsupported, outcome.complete), ("completed", 1, False))
        outcome = self.ask("claude", [CLAUDE_START, {"type": "tool_progress"}, CLAUDE_END])
        self.assertEqual(
            (outcome.events, outcome.complete), ([], True), "a known type that only shows progress leaves no hole"
        )

    def test_reported_failures_are_told_apart(self):
        reported = {
            "authentication": "Invalid API key. Please run login",
            "invalid-model": "The model 'nope' does not exist or you do not have access to it",
            "rate-limit": "429 rate limit reached",
            "permission": "Permission to use Bash was denied",
            "budget": "error_max_budget_usd",
            "client-error": "Something else",
        }
        for name, make in ERRORS.items():
            for kind, message in reported.items():
                with self.subTest(client=name, kind=kind):
                    outcome = self.ask(name, make(message), exit=1)
                    self.assertEqual((outcome.status, outcome.error_kind), ("error", kind), outcome.error)
                    self.assertIn(message.split()[0], outcome.error)

    def test_a_client_that_dies_before_any_event(self):
        message = "Not logged in. Run `codex login` or set CODEX_API_KEY."  # What Codex 0.179.0 prints.
        for name in GOOD:
            with self.subTest(client=name):
                outcome = self.ask(name, [], stderr=message, exit=1)
                self.assertEqual(outcome.error_kind, "authentication", outcome.error)

    def test_a_bad_exit_after_a_complete_answer_is_an_error(self):
        self.assertEqual(self.ask("codex", GOOD["codex"], exit=1).status, "error")

    def test_a_proxy_sign_in_is_a_secret(self):
        given = {name: "" for name in providers.NETWORK}
        with patch.dict(os.environ, {**given, "HTTPS_PROXY": "http://user:hunter22@proxy:1"}):
            found = providers.get("claude", secret="a-key").secrets()
        self.assertLessEqual({"a-key", "user:hunter22", "hunter22"}, set(found))

    def test_a_missing_client(self):
        for name in GOOD:
            outcome = providers.get(name, str(self.tmp / "absent")).simulate("hello", self.tmp)
            self.assertEqual((outcome.status, outcome.error_kind), ("error", "missing-binary"))

    def test_a_timeout_stops_everything_the_client_started(self):
        for name, lines in GOOD.items():
            with self.subTest(client=name):
                pid = self.tmp / f"{name}.pid"
                outcome = self.ask(name, lines[:-1], timeout=6, sleep=30, child=str(pid))
                self.assertEqual(outcome.error_kind, "timeout")
                self.assertTrue(self.gone(int(pid.read_text())), "the client's own child is still running")

    def test_a_cancelled_run_is_not_a_result(self):
        def cancel():
            for _ in range(500):  # A client that never started must fail this test and not hang it.
                if (self.tmp / "pid").exists():
                    break
                time.sleep(0.02)
            harness.stop_all()

        self.addCleanup(harness.STOPPING.clear)
        thread = threading.Thread(target=cancel)
        thread.start()
        outcome = self.ask("claude", GOOD["claude"], sleep=30, child=str(self.tmp / "pid"))
        thread.join()
        self.assertEqual((outcome.status, outcome.error_kind), ("error", "cancelled"))

    def gone(self, pid):
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            # In a container nobody may collect an orphan, which leaves a zombie: ended, but listed.
            status = Path(f"/proc/{pid}/stat")
            if status.exists() and status.read_text().split()[2] == "Z":
                return True
            time.sleep(0.05)
        return False

    def test_real_flags_reach_the_client(self):
        log = self.tmp / "log"
        self.ask("codex", GOOD["codex"], log=str(log))
        args = json.loads(log.read_text())["args"]
        self.assertEqual(args[:2], ["exec", "--json"])
        settings = " ".join(args)
        self.assertIn('default_permissions="look"', settings)
        self.assertIn("permissions.look.network.enabled=false", settings)
        self.assertNotIn('"write"', settings)
        self.assertEqual(args[-2:], ["--", "hello"], "a prompt that starts with a dash must not become a flag")

    def test_only_an_observable_choice_can_be_scored(self):
        self.assertIsNone(providers.trigger_support("claude"))
        self.assertIn("doesn't report which skill", providers.trigger_support("codex"))


class Confinement(unittest.TestCase):
    """The settings and outer sandbox each real run gets."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "home"
        self.workspace = self.home.parent / "workspace"
        self.workspace.mkdir()

    def test_no_run_starts_when_isolation_is_missing(self):
        sentinel = self.home.parent / "ran"
        for name, lines in GOOD.items():
            path = stand_in.write(self.home.parent, name, lines, files={str(sentinel): "ran"})
            missing = patch.object(sandbox, "probe", return_value="bubblewrap (bwrap) is not installed.")
            with missing, self.assertRaisesRegex(sandbox.IsolationError, "bubblewrap"):
                providers.get(name, path, "dummy").act("go", self.workspace, self.home)
        self.assertFalse(sentinel.exists(), "the client was started without isolation")

    def test_no_run_starts_without_a_key(self):
        with patch.dict(os.environ), patch.object(sandbox, "probe", return_value=None):
            os.environ.pop("CODEX_API_KEY", None)
            path = stand_in.write(self.home.parent, "codex", GOOD["codex"])
            with self.assertRaisesRegex(sandbox.IsolationError, "CODEX_API_KEY is not set"):
                providers.get("codex", path).act("go", self.workspace, self.home)

    def test_claude_settings_confine_its_tools(self):
        providers.get("claude", secret="dummy").configure(self.home, self.workspace)
        text = (self.home / ".claude/settings.json").read_text(encoding="utf-8")
        settings = json.loads(text)
        self.assertNotIn("dummy", text)
        box = settings["sandbox"]
        self.assertTrue(box["enabled"] and box["failIfUnavailable"])
        self.assertFalse(box["allowUnsandboxedCommands"])
        self.assertEqual(box["network"], {"allowedDomains": [], "strictAllowlist": True})
        hidden = {item["name"] for item in box["credentials"]["envVars"] if item["mode"] == "deny"}
        self.assertLessEqual({"ANTHROPIC_API_KEY", "HTTPS_PROXY", "https_proxy"}, hidden)
        self.assertTrue(settings["permissions"]["blockReadsOutsideWorkingDirectories"])

    def test_codex_settings_confine_its_tools(self):
        providers.get("codex", secret="dummy").configure(self.home, self.workspace)
        text = (self.home / ".codex/config.toml").read_text(encoding="utf-8")
        self.assertNotIn("dummy", text)
        self.assertIn("[permissions.eval.network]\nenabled = false", text)
        self.assertIn('default_permissions = "eval"', text)
        self.assertIn('approval_policy = "never"', text)

    def test_the_client_gets_one_key_and_little_else(self):
        with patch.dict(os.environ, {"GITHUB_TOKEN": "other", "OPENAI_API_KEY": "other", "ANTHROPIC_API_KEY": "real"}):
            line, env = providers.get("codex", sys.executable, "dummy").confine(["x"], self.workspace, self.home)
        self.assertEqual(env["CODEX_API_KEY"], "dummy")
        self.assertNotIn("dummy", " ".join(line), "every user of the machine can read a command line")
        text = " ".join([*line, *env, *env.values()])
        for name in ("GITHUB_TOKEN", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "real"):
            self.assertNotIn(name, text)
        self.assertNotIn(str(Path.home()) + " ", text)


if __name__ == "__main__":
    unittest.main()
