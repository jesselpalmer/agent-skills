"""Run the release script against a stand-in for GitHub's command line, so nothing is published."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40
# Keeps releases in a JSON file and appends each call to a log. FAIL holds a pattern of calls that fail,
# LATE one of calls that do their work and then report an error, and SHORT makes `create` lose a file without saying so.
GH = r"""#!/usr/bin/env python3
import json, os, re, sys
from pathlib import Path
args, place = sys.argv[1:], Path(os.environ["GH_STATE"])
state = json.loads(place.read_text())
state["calls"].append(" ".join(args))
def leave(status=0, error=""):
    place.write_text(json.dumps(state))
    sys.exit(error or status)
failing = os.environ.get("FAIL") and re.search(os.environ["FAIL"], " ".join(args))
late = os.environ.get("LATE") and re.search(os.environ["LATE"], " ".join(args))
releases = state["releases"]
if args[0] == "api":
    if failing:
        leave(error="gh: Server Error (HTTP 502)")
    if args[1].rsplit("/", 1)[1] in state["tags"]:
        leave()
    leave(error="gh: Not Found (HTTP 404)")
action, tag, rest = args[1], args[2], args[3:]
if action == "create":
    files = [Path(name).name for name in rest if name.endswith(".zip")]
    notes = Path(rest[rest.index("--notes-file") + 1]).read_text()
    releases[tag] = {"draft": "--draft" in rest, "assets": files[:-1] if failing or os.environ.get("SHORT") else files, "notes": notes}
    leave(1 if failing else 0)
if failing:
    leave(error="HTTP 502")
if tag not in releases:
    leave(error="release not found")
if action == "view" and "isDraft" in rest:
    print(json.dumps(releases[tag]["draft"]))
elif action == "view" and "assets" in rest:
    print("\n".join(releases[tag]["assets"]))
elif action == "edit":
    if "--draft=false" in rest:
        releases[tag]["draft"] = False
        state["tags"].append(tag)
    releases[tag]["prerelease"] = "--prerelease" in rest
elif action == "delete":
    del releases[tag]
leave(error="HTTP 502" if late else "")
"""
GIT = f"#!/bin/sh\nprintf '%s\\trefs/heads/main\\n' \"${{MAIN:-{SHA}}}\"\n"


@unittest.skipUnless(shutil.which("zip"), "zip is not installed")
class Publish(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "scripts", self.root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("ci", "panel"):
            (self.root / "skills" / name).mkdir(parents=True)
            (self.root / "skills" / name / "SKILL.md").write_text("x")
        (self.root / "CHANGELOG.md").write_text("# Changelog\n\n## [0.1.0] - 2027-01-15\n\nFirst release.\n")
        (self.root / "bin").mkdir()
        for name, text in (("gh", GH), ("git", GIT)):
            (self.root / "bin" / name).write_text(text)
            (self.root / "bin" / name).chmod(0o755)
        self.state = self.root / "state.json"
        self.save({"skills-latest": {"draft": False, "assets": [], "notes": ""}})

    def save(self, releases, tags=()):
        self.state.write_text(json.dumps({"releases": releases, "tags": list(tags), "calls": []}))

    def publish(self, dry="false", status=0, **more):
        env = {
            **os.environ,
            "PATH": f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "GH_STATE": str(self.state),
            "VERSION": "0.1.0",
            "DRY_RUN": dry,
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_SHA": SHA,
            "GITHUB_REPOSITORY": "o/r",
            "GITHUB_SERVER_URL": "https://github.com",
            **more,
        }
        script = str(self.root / "scripts/publish_release.sh")
        done = subprocess.run([script], env=env, text=True, capture_output=True, check=False)
        self.assertEqual(done.returncode, status, done.stdout + done.stderr)
        self.after = json.loads(self.state.read_text())
        return done.stdout

    def assert_nothing_public(self):
        self.assertEqual(list(self.after["releases"]), ["skills-latest"])
        self.assertEqual(self.after["tags"], [])
        self.assertFalse([call for call in self.after["calls"] if "--draft=false" in call])

    def test_a_release(self):
        self.assertIn("Published https://github.com/o/r/releases/tag/v0.1.0", self.publish())
        release = self.after["releases"]["v0.1.0"]
        self.assertEqual((release["draft"], release["assets"]), (False, ["ci.zip", "panel.zip"]))
        self.assertEqual(release["notes"], "First release.\n")
        self.assertEqual(self.after["tags"], ["v0.1.0"])
        self.assertTrue(self.after["releases"]["skills-latest"]["prerelease"])
        self.assertIn(f"--target {SHA}", " ".join(self.after["calls"]))

    def test_a_dry_run_makes_the_draft_and_publishes_nothing(self):
        said = self.publish("true", GITHUB_REF="refs/heads/release", MAIN="b" * 40)
        self.assertIn("Nothing was published", said)
        self.assertIn("Deleted the draft v0.1.0", said)
        self.assertTrue([call for call in self.after["calls"] if call.startswith("release create v0.1.0")])
        self.assert_nothing_public()
        self.assertFalse([call for call in self.after["calls"] if call.startswith("release edit")])

    def test_a_release_needs_the_newest_commit_of_main(self):
        self.assertIn("from main only", self.publish(status=1, GITHUB_REF="refs/heads/topic"))
        self.assertIn("Start the workflow again", self.publish(status=1, MAIN="b" * 40))
        self.assertEqual(self.after["calls"], [])

    def test_a_version_that_is_not_the_newest_section(self):
        for dry in ("true", "false"):
            self.publish(dry, status=1, VERSION="0.2.0")
            self.assertEqual(self.after["calls"], [])

    def test_a_version_that_exists_is_kept(self):
        for dry in ("true", "false"):
            for releases, tags, words in (
                ({}, ["v0.1.0"], "Tag v0.1.0 already exists"),
                ({"v0.1.0": {"draft": True, "assets": [], "notes": "mine"}}, [], "A release named v0.1.0 already"),
            ):
                with self.subTest(dry=dry, words=words):
                    self.save(releases, tags)
                    self.assertIn(words, self.publish(dry, status=1))
                    self.assertEqual((self.after["releases"], self.after["tags"]), (releases, tags))

    def test_an_answer_that_is_not_a_plain_no_stops_the_run(self):
        for calls in ("^api", "^release view v0.1.0$"):
            with self.subTest(calls=calls):
                self.assertIn("Could not check", self.publish(status=1, FAIL=calls))
                self.assert_nothing_public()

    def test_a_failure_before_publishing_leaves_no_draft(self):
        for calls in ("^release create", "--draft=false"):
            for dry in ("true", "false") if "create" in calls else ("false",):
                with self.subTest(calls=calls, dry=dry):
                    self.assertIn("Deleted the draft", self.publish(dry, status=1, FAIL=calls))
                    self.assertEqual((list(self.after["releases"]), self.after["tags"]), (["skills-latest"], []))

    def test_a_draft_that_lost_a_file_is_not_published(self):
        for dry in ("true", "false"):
            with self.subTest(dry=dry):
                said = self.publish(dry, status=1, SHORT="1")
                self.assertIn("don't match the build", said)
                self.assertNotIn("ready to publish", said)
                self.assert_nothing_public()

    def test_a_draft_that_may_be_left_behind_is_an_error(self):
        for calls, words in (("^release delete", "Delete it by hand"), ("isDraft", "delete it by hand")):
            with self.subTest(calls=calls):
                self.save({})
                self.assertIn(words, self.publish("true", status=1, FAIL=calls))

    def test_a_release_that_went_out_despite_an_error_is_kept(self):
        self.assertIn("v0.1.0 is published, although", self.publish(status=1, LATE="--draft=false"))
        self.assertFalse(self.after["releases"]["v0.1.0"]["draft"])

    def test_a_published_release_stays_when_skills_latest_fails(self):
        for calls in ("view skills-latest", "edit skills-latest"):
            with self.subTest(calls=calls):
                self.save({"skills-latest": {"draft": False, "assets": [], "notes": ""}})
                self.assertIn("::warning::v0.1.0 is published", self.publish(FAIL=calls))
                self.assertFalse(self.after["releases"]["v0.1.0"]["draft"])

    def test_the_workflow_sets_what_the_script_needs(self):
        workflow = (ROOT / ".github/workflows/publish.yml").read_text(encoding="utf-8")
        self.assertIn("- run: scripts/publish_release.sh\n", workflow)
        self.assertIn("DRY_RUN: ${{ inputs.dry_run }}\n", workflow)
        self.assertRegex(
            workflow, re.compile(r"^      dry_run:\n(?:        .*\n)*        type: boolean$", re.MULTILINE)
        )
        # Without a clear answer the script stops, rather than publish.
        for unclear in ("", "yes"):
            self.publish(unclear, status=1)
            self.assertEqual(self.after["calls"], [])


if __name__ == "__main__":
    unittest.main()
