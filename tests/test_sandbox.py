"""Check that code an agent wrote can't leave its folder, and never starts when that isn't certain."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))

import sandbox

PROBLEM = sandbox.probe()
# CI on Linux sets REQUIRE_ISOLATION, so these tests can't be skipped there by accident.
needs_isolation = unittest.skipIf(PROBLEM and not os.environ.get("REQUIRE_ISOLATION"), PROBLEM or "")


class Refusals(unittest.TestCase):
    def test_nothing_untrusted_starts_without_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            sentinel = Path(tmp).resolve() / "ran"
            command = [sys.executable, "-c", f"open({str(sentinel)!r}, 'w')"]
            with patch.object(sandbox, "probe", return_value="bubblewrap (bwrap) is not installed."):
                with self.assertRaisesRegex(sandbox.IsolationError, "Refusing to run untrusted code: bubblewrap"):
                    sandbox.run(command, tmp, write=[tmp])
                self.assertFalse(sentinel.exists())
                # A reviewed example from this repository may still run.
                self.assertEqual(sandbox.run(command, tmp, reviewed=True).code, 0)
            self.assertTrue(sentinel.exists())

    def test_a_missing_tool_and_another_system_are_problems(self):
        self.addCleanup(sandbox.probe.cache_clear)
        for change, words in (
            ({"sys.platform": "darwin"}, "needs Linux"),
            ({"shutil.which": lambda _: None}, "not inst"),
        ):
            sandbox.probe.cache_clear()
            (name, value), *_ = change.items()
            platform = value if name == "sys.platform" else "linux"
            which = value if name == "shutil.which" else (lambda _: "/usr/bin/bwrap")
            with patch.object(sandbox.sys, "platform", platform), patch.object(sandbox.shutil, "which", which):
                self.assertIn(words, sandbox.probe())


@needs_isolation
class Isolation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.inside = self.root / "inside"
        self.inside.mkdir()
        (self.root / "secret").write_text("dummy", encoding="utf-8")

    def run_python(self, code, *args, **options):
        return sandbox.run([sandbox.python(), "-c", code, *args], self.inside, write=[self.inside], **options)

    def test_isolation_works_here(self):
        self.assertIsNone(PROBLEM)

    def test_files_outside_are_out_of_reach(self):
        done = self.run_python("import sys; open(sys.argv[1]).read()", self.root / "secret")
        self.assertIn("FileNotFoundError", done.err)
        done = self.run_python("import sys; open(sys.argv[1], 'w').write('x')", self.root / "secret")
        self.assertEqual((self.root / "secret").read_text(), "dummy")
        done = self.run_python("import sys; open(sys.argv[1]).read()", ROOT / "evals/taskkit.py")
        self.assertIn("FileNotFoundError", done.err, "the scorer itself is out of reach too")

    def test_credentials_are_out_of_reach(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "dummy", "GITHUB_TOKEN": "dummy"}):
            done = self.run_python("import os; print(sorted(os.environ))")
            self.assertNotIn("KEY", done.out)
            self.assertNotIn("TOKEN", done.out)
            # The parent's environment must not be readable through /proc either.
            done = self.run_python(
                "import glob\nfor p in glob.glob('/proc/[0-9]*/environ'):\n    print(open(p, 'rb').read())"
            )
            self.assertNotIn("ANTHROPIC_API_KEY", done.out)

    def test_a_link_does_not_lead_outside(self):
        (self.inside / "link").symlink_to(self.root / "secret")
        self.assertIn("FileNotFoundError", self.run_python("open('link').read()").err)

    def test_a_read_only_folder_stays_so(self):
        done = sandbox.run([sandbox.python(), "-c", "open('x', 'w')"], self.inside, read=[self.inside])
        self.assertIn("Read-only file system", done.err)

    def test_time_and_background_processes_end(self):
        seconds = str(1_000_000 + os.getpid())
        code = "import subprocess, sys, time; subprocess.Popen(['sleep', sys.argv[1]]); time.sleep(30)"
        done = self.run_python(code, seconds, timeout=1.5)
        self.assertTrue(done.timed_out)
        for _ in range(100):
            running = [p for p in Path("/proc").glob("[0-9]*/cmdline") if seconds.encode() in self.read(p)]
            if not running:
                return
            time.sleep(0.05)
        self.fail(f"still running: {running}")

    def read(self, path):
        try:
            return path.read_bytes()
        except OSError:
            return b""


if __name__ == "__main__":
    unittest.main()
