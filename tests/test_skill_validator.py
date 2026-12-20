"""Check the wrapper that runs skill-validator in CI, using a stand-in for the tool."""

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import run_skill_validator

# Prints the JSON in FAKE_REPORT and exits with FAKE_CODE, as skill-validator check -o json would.
FAKE = """import os, sys, time
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
sys.stdout.write(os.environ.get("FAKE_REPORT", ""))
sys.stderr.write("fake stderr")
sys.exit(int(os.environ.get("FAKE_CODE", "0")))
"""


def result(level, message, file="SKILL.md"):
    return {"level": level, "category": "Structure", "message": message, "file": file}


def skill(root, name, *results, contamination="low"):
    """A per-skill report whose error and warning counts match its results, as the tool's do."""
    return {
        "skill_dir": str(root / name),
        "errors": sum(r["level"] == "error" for r in results),
        "warnings": sum(r["level"] == "warning" for r in results),
        "results": [result("pass", "SKILL.md found"), result("info", "agents/ allowed"), *results],
        "contamination_analysis": {"contamination_level": contamination, "contamination_score": 0.7},
    }


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        if os.name == "nt":
            self.skipTest("the stand-in is a shell launcher")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Resolved, as the script resolves it: macOS temp folders sit behind a /var symlink.
        self.root = (Path(temp.name) / "skills").resolve()
        for name in ("alpha", "beta"):
            (self.root / name).mkdir(parents=True)
            (self.root / name / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
        # A shell launcher runs the stand-in with this test's Python.
        launcher = Path(temp.name) / "fake.py"
        launcher.write_text(FAKE, encoding="utf-8")
        self.bin = Path(temp.name) / "skill-validator"
        self.bin.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{launcher}" "$@"\n', encoding="utf-8")
        self.bin.chmod(0o755)

    def run_wrapper(self, report, code=0, env=None):
        environ = {"FAKE_REPORT": report if isinstance(report, str) else json.dumps(report), "FAKE_CODE": str(code)}
        environ.update(env or {})
        out, err = io.StringIO(), io.StringIO()
        patch_env = unittest.mock.patch.dict(os.environ, environ)
        with patch_env, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = run_skill_validator.main(["--bin", str(self.bin), "--skills", str(self.root)])
        return status, out.getvalue() + err.getvalue()

    def test_accepts_links_to_existing_sibling_skills(self):
        report = {
            "skills": [
                skill(self.root, "alpha", result("error", "internal link escapes skill directory: ../beta/SKILL.md")),
                skill(self.root, "beta", result("error", "internal link escapes skill directory: ../alpha/SKILL.md")),
            ]
        }
        status, output = self.run_wrapper(report, code=1)
        self.assertEqual(status, 0, output)
        self.assertIn("0 problems, 2 sibling skill links accepted", output)

    def test_reports_other_escapes_and_warnings(self):
        report = {
            "skills": [
                skill(
                    self.root,
                    "alpha",
                    result("error", "internal link escapes skill directory: ../missing/SKILL.md"),
                    result("error", "internal link escapes skill directory: ../beta/notes.md"),
                    result("error", "internal link escapes skill directory: ../alpha/SKILL.md"),
                ),
                skill(self.root, "beta", result("warning", "description looks like a keyword list")),
            ]
        }
        status, output = self.run_wrapper(report, code=1)
        self.assertEqual(status, 1)
        self.assertIn("alpha: error: internal link escapes skill directory: ../missing/SKILL.md", output)
        self.assertIn("../beta/notes.md", output)
        self.assertIn("alpha: error: internal link escapes skill directory: ../alpha/SKILL.md", output)
        self.assertIn("beta: warning: description looks like a keyword list", output)
        self.assertIn("4 problems, 0 sibling skill links accepted", output)

    def test_annotates_findings_in_github_actions(self):
        report = {
            "skills": [skill(self.root, "alpha", result("warning", "50% over\nbudget")), skill(self.root, "beta")]
        }
        status, output = self.run_wrapper(report, code=2, env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(status, 1)
        self.assertIn(f"::warning file={self.root / 'alpha' / 'SKILL.md'}::50%25 over%0Abudget", output)

    def test_annotates_repository_paths_relative_to_the_root(self):
        report = {"skills": [skill(self.root, "alpha", result("warning", "x", file=None)), skill(self.root, "beta")]}
        with unittest.mock.patch.object(run_skill_validator, "ROOT", self.root.parent):
            status, output = self.run_wrapper(report, code=2, env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(status, 1)
        self.assertIn("::warning file=skills/alpha/SKILL.md::x", output)

    def test_escapes_annotation_paths(self):
        self.assertEqual(run_skill_validator.annotation("error", "a,b:c%", "m"), "::error file=a%2Cb%3Ac%25::m")

    def test_reports_high_contamination(self):
        report = {"skills": [skill(self.root, "alpha", contamination="high"), skill(self.root, "beta")]}
        status, output = self.run_wrapper(report)
        self.assertEqual(status, 1)
        self.assertIn("alpha: error: high cross-language contamination (score 0.7)", output)

    def test_reports_high_contamination_in_references(self):
        alpha = skill(self.root, "alpha")
        alpha["references_contamination_analysis"] = {"contamination_level": "high", "contamination_score": 0.6}
        alpha["reference_reports"] = [
            {"file": "references/a.md", "contamination_analysis": {"contamination_level": "high"}},
            {"file": "references/b.md", "contamination_analysis": {"contamination_level": "low"}},
        ]
        status, output = self.run_wrapper({"skills": [alpha, skill(self.root, "beta")]}, env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(status, 1)
        self.assertIn(f"::error file={self.root / 'alpha' / 'references' / 'a.md'}::high", output)
        self.assertIn("alpha: error: high cross-language contamination (score 0.6)", output)
        self.assertNotIn("b.md", output)

    def test_fails_when_the_tool_hangs(self):
        with unittest.mock.patch.object(run_skill_validator, "TIMEOUT", 0.5):
            status, output = self.run_wrapper("", env={"FAKE_SLEEP": "5"})
        self.assertEqual(status, 1)
        self.assertIn("did not finish in 0.5 seconds", output)

    def test_passes_a_clean_report(self):
        status, output = self.run_wrapper({"skills": [skill(self.root, "alpha"), skill(self.root, "beta")]})
        self.assertEqual(status, 0, output)
        self.assertIn("checked 2 skills: 0 problems", output)

    def test_fails_when_the_tool_does_not_check(self):
        for report, code, expected in (
            ("", 3, "fake stderr\nerror: "),
            ("not json", 0, "could not read"),
            ({"skills": [{"results": []}]}, 0, "could not read"),
            (
                {"skills": [skill(self.root, "alpha")]},
                0,
                "checked 1 skills, expected 2 (missing: beta; unexpected: none)",
            ),
            (
                {"skills": [skill(self.root, n) for n in ("alpha", "beta", "gamma")]},
                0,
                "(missing: none; unexpected: gamma)",
            ),
            # The tool counted a problem that isn't in its results, say under a new level.
            ({"skills": [dict(skill(self.root, "alpha"), errors=1), skill(self.root, "beta")]}, 1, "1 errors"),
            ({"skills": [skill(self.root, "alpha"), skill(self.root, "beta")]}, 1, "exited with 1 but listed no"),
        ):
            with self.subTest(report=report, code=code):
                status, output = self.run_wrapper(report, code=code)
                self.assertEqual(status, 1)
                self.assertIn(expected, output)

    def test_reads_a_single_skill_report(self):
        (self.root / "beta" / "SKILL.md").unlink()
        status, output = self.run_wrapper(skill(self.root, "alpha"))
        self.assertEqual(status, 0, output)
        self.assertIn("checked 1 skills: 0 problems", output)

    def test_fails_when_there_are_no_skills(self):
        for name in ("alpha", "beta"):
            (self.root / name / "SKILL.md").unlink()
        status, output = self.run_wrapper({"skills": []})
        self.assertEqual(status, 1)
        self.assertIn("no skills found", output)

    def test_fails_when_the_tool_is_missing(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            status = run_skill_validator.main(["--bin", str(self.root / "nope"), "--skills", str(self.root)])
        self.assertEqual(status, 1)
        self.assertIn("could not run", err.getvalue())


class PinTests(unittest.TestCase):
    def test_every_install_uses_the_ci_version(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        version = re.search(r"SKILL_VALIDATOR_VERSION: (v\S+)", ci).group(1)
        for path in (".github/workflows/evals.yml", "CONTRIBUTING.md"):
            with self.subTest(path=path):
                text = (ROOT / path).read_text(encoding="utf-8")
                pins = re.findall(r"cmd/skill-validator@(\S+)", text)
                self.assertTrue(pins, f"{path} installs no skill-validator")
                self.assertEqual(set(pins), {version})


if __name__ == "__main__":
    unittest.main()
