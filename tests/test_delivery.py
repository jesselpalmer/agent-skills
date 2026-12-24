"""Check the delivery record and revision helper on temporary repositories it owns."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/deliver/scripts/delivery.py"
sys.path.insert(0, str(SCRIPT.parent))
sys.dont_write_bytecode, before = True, sys.dont_write_bytecode  # Keep caches out of the skill's folder.

import delivery

sys.dont_write_bytecode = before


class GitCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1")
        env.update(XDG_STATE_HOME=str(self.root / "state"))
        for who in ("AUTHOR", "COMMITTER"):
            env.update({f"GIT_{who}_NAME": "Test", f"GIT_{who}_EMAIL": "test@example.org"})
        clean = patch.dict(os.environ, env, clear=True)
        clean.start()
        self.addCleanup(clean.stop)
        self.git("init", "-q", "-b", "main")
        # Git's own upkeep runs in the background, where it changes files while a test compares them.
        self.git("config", "maintenance.auto", "false")
        self.base = self.commit("first")

    def git(self, *args, cwd=None):
        done = subprocess.run(["git", *args], cwd=cwd or self.repo, text=True, capture_output=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, message, cwd=None, **files):
        for name, text in files.items():
            Path(cwd or self.repo, name).write_text(text, encoding="utf-8")
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "--allow-empty", "-m", message, cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def use_reftables(self):
        """Go on in a new repository that keeps its refs in reftables, Git's planned default from 3.0."""
        repo = self.root / "reftable"
        command = ["git", "init", "-q", "-b", "main", "--ref-format=reftable", str(repo)]
        if subprocess.run(command, capture_output=True, check=False).returncode:
            self.skipTest("Git lacks reftables")
        self.repo = repo
        self.git("config", "maintenance.auto", "false")
        self.base = self.commit("first")


class Delivery(GitCase):
    status = 0  # What reconcile should exit with.

    def call(self, *args, status=0, repo=None):
        command = [sys.executable, "-B", str(SCRIPT), "--repo", str(repo or self.repo), *map(str, args)]
        done = subprocess.run(command, cwd=self.root, text=True, capture_output=True, check=False)
        self.assertEqual(done.returncode, status, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def refused(self, words, *args, **options):
        found = self.call(*args, status=1, **options)
        self.assertIn(words, found["refused"])

    def start(self):
        self.record = Path(self.call("start")["record"])
        return self.record

    def plan(self, kind, locator, *extra, **options):
        fixed = ("--purpose", "test", "--creator", "lead", "--disposal", "after merge")
        return self.call("plan", self.record, "--kind", kind, "--locator", locator, *fixed, *extra, **options)

    def worktree(self, name="topic", **options):
        fixed = ("--base", self.base, "--purpose", "the change", "--creator", "lead")
        path = self.root / name
        return self.call("worktree", self.record, "--branch", name, "--path", path, *fixed, **options)

    def live(self, name):
        rows = self.call("reconcile", self.record, status=self.status)["resources"]
        return next(row["live"] for row in rows if row["id"] == name)


class Records(Delivery):
    def test_a_record_is_private_and_outside_every_checkout(self):
        record = self.start()
        self.assertEqual(record.parent, self.root / "state/codepail/deliver")
        self.assertEqual(record.stat().st_mode & 0o077, 0)
        self.refused("inside", "start", "--record", self.repo / "record")
        (self.root / "link").symlink_to(self.repo)
        self.refused("inside", "start", "--record", self.root / "link/record")
        self.refused("already exists", "start", "--record", record)

    def test_a_worktree_is_made_from_an_exact_commit_and_recorded(self):
        self.start()
        self.commit("second")
        made = self.worktree()
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.root / "topic"), self.base)
        self.assertEqual(self.git("status", "--porcelain", "--ignored", cwd=self.root / "topic"), "")
        found = self.call("reconcile", self.record)
        self.assertEqual({row["live"] for row in found["resources"]}, {"unchanged"})
        self.assertEqual(made["branch"], "refs/heads/topic")

    def test_a_worktree_never_takes_over_something_that_exists(self):
        self.start()
        self.git("branch", "taken")
        self.refused("already exists", *self.arguments("taken", "new"))
        (self.root / "folder").mkdir()
        self.refused("already exists", *self.arguments("new", "folder"))
        (self.root / "link").symlink_to(self.root / "nowhere")
        self.refused("already exists", *self.arguments("new", "link"))
        (self.root / "real").mkdir()
        (self.root / "alias").symlink_to(self.root / "real")
        self.refused("reached through a link", *self.arguments("new", "alias/new"))
        self.refused("not a commit", *self.arguments("new", "new", base="missing"))
        self.assertEqual(self.call("show", self.record)["resources"], [], "a refused step leaves nothing pending")

    def arguments(self, branch, path, base=None):
        fixed = ("--base", base or self.base, "--purpose", "x", "--creator", "lead")
        return ("worktree", self.record, "--branch", branch, "--path", self.root / path, *fixed)

    def test_hooks_do_not_run(self):
        self.start()
        hook = self.repo / ".git/hooks/post-checkout"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {self.root}/ran\n")
        hook.chmod(0o755)
        self.worktree()
        self.assertFalse((self.root / "ran").exists())

    def test_an_empty_repository_has_nothing_to_start_from(self):
        empty = self.root / "empty"
        self.git("init", "-q", str(empty))
        record = self.call("start", repo=empty)["record"]
        self.record = record
        self.refused("no commit to start from", *self.arguments("a", "b", base="HEAD"), repo=empty)

    def test_a_record_belongs_to_one_repository(self):
        self.start()
        other = self.root / "other"
        self.git("clone", "-q", str(self.repo), str(other))
        self.refused("not the repository", "reconcile", self.record, repo=other)

    def test_an_interrupted_creation_is_recovered_only_with_proof(self):
        self.start()
        with patch.object(delivery, "confirm", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            delivery.main(["--repo", str(self.repo), *map(str, self.arguments("topic", "topic"))])
        self.status = 3
        rows = {row["kind"]: row for row in self.call("reconcile", self.record, status=3)["resources"]}
        self.assertEqual({kind: row["live"] for kind, row in rows.items()}, {"branch": "ours", "worktree": "ours"})
        self.call("confirm", self.record, rows["worktree"]["id"])
        # Someone else's branch with a planned name proves nothing.
        planned = self.plan("branch", "refs/heads/later")["id"]
        self.assertEqual(self.live(planned), "absent")
        self.git("branch", "later")
        self.assertEqual(self.live(planned), "unproven")
        self.refused("isn't proof", "confirm", self.record, planned)

    def test_an_interrupted_write_changes_nothing(self):
        self.start()
        self.worktree()
        (self.record / "events/.partial-x").write_text('{"resource": "r-')
        self.assertEqual(self.call("reconcile", self.record)["unreadable_entries"], [])
        (self.record / "events/00000000000000000001-bad.json").write_text("{")
        self.assertEqual(len(self.call("reconcile", self.record, status=3)["unreadable_entries"]), 1)

    def test_parallel_writers_lose_nothing(self):
        self.start()
        name = self.worktree()["ids"]["worktree"]
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: self.call("use", self.record, name, f"helper-{n}"), range(16)))
        found = next(r for r in self.call("show", self.record)["resources"] if r["id"] == name)
        self.assertEqual(sorted(found["consumers"]), sorted(f"helper-{n}" for n in range(16)))

    def test_two_writers_cannot_track_one_new_thing(self):
        self.start()

        def make(_):
            command = [sys.executable, "-B", str(SCRIPT), "--repo", str(self.repo), *map(str, self.arguments("t", "t"))]
            return subprocess.run(command, capture_output=True, check=False).returncode

        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sorted(pool.map(make, range(6))), [0, 1, 1, 1, 1, 1])
        rows = self.call("show", self.record)["resources"]
        live = [row["locator"] for row in rows if row["state"] != "never created"]
        self.assertEqual(sorted(live), sorted({"refs/heads/t", str(self.root / "t")}))

    def test_a_plan_made_while_another_is_checked_cannot_double_up(self):
        self.start()
        check, once = delivery.check_absent, []

        def slow(*args):
            check(*args)
            if not once:
                once.append(self.plan("path", self.root / "scratch"))

        given = ("plan", self.record, *self.scratch())
        with patch.object(delivery, "check_absent", slow), patch("builtins.print"):
            self.assertEqual(delivery.main(["--repo", str(self.repo), *map(str, given)]), 1)
        self.assertEqual(len(self.call("show", self.record)["resources"]), 1)

    def test_a_damaged_plan_is_named(self):
        self.start()
        self.plan("path", self.root / "scratch")
        next((self.record / "events").iterdir()).write_text("{")
        self.refused("can't be read", "plan", self.record, *self.scratch())

    def test_a_name_can_be_planned_again_once_its_first_entry_ended(self):
        self.start()
        for _ in range(3):
            name = self.plan("path", self.root / "scratch")["id"]
            self.refused("already tracks", "plan", self.record, *self.scratch())
            self.call("settle", self.record, name, "never created", "--evidence", "x")

    def scratch(self):
        fixed = ("--purpose", "x", "--creator", "lead", "--disposal", "never")
        return ("--kind", "path", "--locator", self.root / "scratch", *fixed)

    def test_a_folder_used_since_needs_evidence_before_removal(self):
        self.start()
        name = self.plan("path", self.root / "scratch")["id"]
        (self.root / "scratch").mkdir()
        self.call("confirm", self.record, name, "--evidence", "mkdir returned 0")
        self.assertEqual(self.live(name), "unchanged")
        (self.root / "scratch/file").write_text("x")
        if self.live(name) == "used":  # A file system that shows birth times can tell by itself.
            self.refused("Show that nobody", "removing", self.record, name, "--operation", "rm")
        self.call("removing", self.record, name, "--operation", "rm", "--evidence", "exclusive access since then")

    def test_something_inside_that_is_still_needed_holds_the_removal(self):
        self.start()
        name = self.worktree()["ids"]["worktree"]
        self.plan("path", self.root / "topic/cache", "--origin", "shared")
        self.refused("inside", "removing", self.record, name, "--operation", "git worktree remove")

    def test_a_use_that_starts_during_a_removal_wins(self):
        self.start()
        name = self.worktree()["ids"]["worktree"]
        real = delivery.assess

        def assess(item, record, cwd):
            record.add(name, "used", consumer="late")
            return real(item, record, cwd)

        given = ("removing", self.record, name, "--operation", "git worktree remove")
        with patch.object(delivery, "assess", assess), patch("builtins.print"):
            self.assertEqual(delivery.main(["--repo", str(self.repo), *map(str, given)]), 1)
        found = {r["id"]: r for r in self.call("show", self.record)["resources"]}[name]
        self.assertEqual((found["state"], found["consumers"]), ("created", ["late"]))

    def test_a_folder_that_cannot_be_seen_is_not_removed(self):
        self.start()
        name = self.worktree()["ids"]["worktree"]
        given = ("settle", self.record, name, "removed", "--evidence", "x")
        with patch.object(delivery, "live", return_value="can't look at it"), patch("builtins.print"):
            self.assertEqual(delivery.main(["--repo", str(self.repo), *map(str, given)]), 1)

    def test_entries_without_hard_links_and_with_a_clock_that_went_back(self):
        self.start()
        events = Path(self.record) / "events"
        with patch.object(delivery.os, "link", side_effect=OSError("no hard links")):
            delivery.write_new(events, "x", b"one")
            with self.assertRaises(FileExistsError):
                delivery.write_new(events, "x", b"two")
            real, calls = os.fsync, []

            def fsync(handle):
                calls.append(1)
                if len(calls) == 2:
                    raise OSError("disk full")
                real(handle)

            with patch.object(delivery.os, "fsync", fsync), self.assertRaises(OSError):
                delivery.write_new(events, "y", b"half")
        self.assertEqual((events / "x").read_bytes(), b"one")
        self.assertFalse((events / "y").exists())
        record = delivery.Record(self.record)
        for now, change in ((2000, "first"), (1000, "second")):
            with patch.object(delivery.time, "time_ns", return_value=now):
                record.add("r-1", change)
        self.assertEqual([event["change"] for event in record.events()[0]], ["first", "second"])

    def test_nothing_inside_can_be_used_while_its_place_goes(self):
        self.start()
        name = self.worktree()["ids"]["worktree"]
        inside = self.plan("path", self.root / "topic/cache")["id"]
        self.call("removing", self.record, name, "--operation", "git worktree remove")
        self.refused("nothing may start using", "use", self.record, inside, "agentB")
        new = ("plan", self.record, "--kind", "path", "--purpose", "p", "--creator", "c", "--disposal", "d")
        for place in ("topic", "topic/other"):
            found = (*new, "--locator", self.root / place, "--origin", "shared")
            self.refused("nothing may start using", *found)

    def test_long_text_is_redacted_quickly(self):
        start = time.monotonic()
        for text in ("A" * 40000, "password" * 5000, "-" * 40000):
            delivery.redact(text)
        self.assertLess(time.monotonic() - start, 5)

    def test_a_branch_without_a_reflog(self):
        self.git("config", "core.logAllRefUpdates", "false")
        self.start()
        ids = self.worktree()["ids"]
        self.git("worktree", "remove", str(self.root / "topic"))
        self.status = 3
        self.assertEqual(self.live(ids["branch"]), "used", "nothing shows that it is the same branch")
        given = ("removing", self.record, ids["branch"], "--operation", "git branch -d")
        self.refused("Say how you know", *given)
        self.call(*given, "--evidence", "nobody else worked here")

    def test_reftable_storage_never_passes_another_branch_off_as_ours(self):
        # Without a reflog file, only this run's worktree shows that a branch is still its own.
        self.use_reftables()
        self.start()
        ids = self.worktree()["ids"]
        self.assertEqual(self.live(ids["branch"]), "unchanged")
        self.git("worktree", "remove", str(self.root / "topic"))
        self.git("branch", "-D", "topic")
        self.git("branch", "topic")
        self.status = 3
        self.assertEqual(self.live(ids["branch"]), "used", "the same commit, in a branch made by someone else")
        given = ("removing", self.record, ids["branch"], "--operation", "git branch -d")
        self.refused("Say how you know", *given)
        self.commit("later")
        self.git("branch", "-f", "topic")
        self.assertEqual(self.live(ids["branch"]), "unproven")
        self.refused("unproven", *given)

    def test_a_recreated_branch_is_not_ours_but_a_rebased_one_is(self):
        self.start()
        ids = self.worktree()["ids"]
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "other", cwd=self.root / "topic")
        self.assertEqual(self.live(ids["branch"]), "rewritten")
        self.git("worktree", "remove", "--force", str(self.root / "topic"))
        self.status = 3
        self.assertEqual(self.live(ids["branch"]), "rewritten", "its reflog shows that it is the same branch")
        self.git("branch", "-D", "topic")
        os.environ["GIT_COMMITTER_DATE"] = "2030-01-01T00:00:00Z"  # Later than the run's own branch.
        self.git("branch", "topic")
        self.assertEqual(self.live(ids["branch"]), "unproven", "the same commit, in a branch made by someone else")
        self.commit("later", cwd=None)
        self.git("branch", "-f", "topic")
        self.assertEqual(self.live(ids["branch"]), "unproven", "every later branch contains the recorded base")
        self.refused("unproven", "removing", self.record, ids["branch"], "--operation", "git branch -d")
        self.git("branch", "-f", "topic", self.git("commit-tree", "-m", "orphan", "main^{tree}"))
        self.assertEqual(self.live(ids["branch"]), "replaced")
        self.git("branch", "-D", "topic")
        self.git("branch", "topic/more")
        self.assertEqual(self.live(ids["branch"]), "absent")

    def test_one_damaged_entry_does_not_hide_the_others(self):
        self.start()
        ids = self.worktree()["ids"]
        for path in (self.record / "events").iterdir():
            if ids["branch"] in path.read_text() and '"planned"' in path.read_text():
                path.write_text('{"resource"')
        self.status = 3
        self.assertEqual((self.live(ids["branch"]), self.live(ids["worktree"])), ("unknown", "unchanged"))
        self.refused("can't be read", "removing", self.record, ids["branch"], "--operation", "x")

    def test_the_repository_cannot_run_a_program_at_checkout(self):
        self.start()
        self.git("config", "filter.x.smudge", f"touch {self.root}/ran; cat")
        self.refused("sets its own Git filters", *self.arguments("topic", "topic"))
        self.assertFalse((self.root / "ran").exists())

    def test_repeating_a_step_is_harmless(self):
        self.start()
        ids = self.worktree()["ids"]
        for _ in range(3):
            self.assertTrue(self.call("confirm", self.record, ids["worktree"])["repeated"])
            self.call("use", self.record, ids["worktree"], "review")
        self.call("release", self.record, ids["worktree"], "review")
        self.call("release", self.record, ids["worktree"], "review")
        found = {r["id"]: r for r in self.call("show", self.record)["resources"]}
        self.assertEqual(found[ids["worktree"]]["consumers"], [])
        self.assertEqual(found[ids["worktree"]]["state"], "created")

    def test_replaced_and_advanced_resources_are_told_apart(self):
        self.start()
        ids = self.worktree()["ids"]
        self.commit("more", cwd=self.root / "topic", new="x")
        self.assertEqual((self.live(ids["branch"]), self.live(ids["worktree"])), ("advanced", "advanced"))
        self.status = 3
        self.git("worktree", "remove", str(self.root / "topic"))
        self.assertEqual(self.live(ids["worktree"]), "absent")
        self.git("worktree", "add", "-q", str(self.root / "topic"), "topic")
        self.assertEqual(self.live(ids["worktree"]), "replaced")
        self.refused("replaced", "removing", self.record, ids["worktree"], "--operation", "git worktree remove")

    def test_removal_waits_for_every_consumer_and_survives_an_interruption(self):
        self.start()
        name = self.worktree()["ids"]["worktree"]
        operation = ("--operation", "git worktree remove topic")
        for who in ("review", "integration"):
            self.call("use", self.record, name, who)
        self.call("release", self.record, name, "review")
        self.refused("still used by integration", "removing", self.record, name, *operation)
        self.call("release", self.record, name, "integration")
        self.call("removing", self.record, name, *operation)
        self.status = 3
        self.assertEqual(self.live(name), "unchanged")
        self.refused("is pending removal", "removing", self.record, name, *operation)
        self.refused("is still there", "settle", self.record, name, "removed", "--evidence", "x")
        self.git("worktree", "remove", str(self.root / "topic"))
        self.assertEqual(self.live(name), "absent")
        self.refused("nothing may start using", "use", self.record, name, "late")
        self.call("settle", self.record, name, "removed", "--evidence", "path and registration are gone")
        self.refused("nothing may start using", "use", self.record, name, "late")
        # The name comes back, but not as ours.
        (self.root / "topic").mkdir()
        self.status = 0
        self.assertEqual(self.live(name), "present")

    def test_adopted_and_uncertain_resources_are_never_removed(self):
        self.start()
        self.git("branch", "theirs")
        self.refused("already exists", "plan", self.record, *self.branch("theirs"))
        for origin in ("adopted", "shared", "uncertain"):
            name = self.call("plan", self.record, *self.branch("theirs"), "--origin", origin)["id"]
            self.refused(f"is {origin}", "removing", self.record, name, "--operation", "git branch -d theirs")

    def branch(self, name):
        fixed = ("--purpose", "x", "--creator", "lead", "--disposal", "never")
        return ("--kind", "branch", "--locator", f"refs/heads/{name}", *fixed)

    def test_a_service_needs_its_instance_and_stays_unknown(self):
        self.start()
        name = self.plan("service", "postgres://localhost/eval-123")["id"]
        self.refused("instance ID", "confirm", self.record, name, "--evidence", "x")
        self.call("confirm", self.record, name, "--identity", "eval-123", "--evidence", "create output")
        self.status = 3
        self.assertEqual(self.live(name), "unknown")

    def test_another_release_is_refused(self):
        about = json.loads((self.start() / "about.json").read_text())
        (self.record / "about.json").write_text(json.dumps({**about, "workflow_version": "2"}))
        self.refused("Finish the run with the release that started it", "show", self.record)
        skill = (SCRIPT.parents[1] / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(f'workflow-version: "{delivery.WORKFLOW_VERSION}"', skill)


class Evidence(Delivery):
    def test_evidence_is_redacted_and_outlives_the_checkout(self):
        self.start()
        self.worktree()
        log = self.root / "topic/test.log"
        secret = "sk-" + "a" * 30
        log.write_text(f"ok\nANTHROPIC_API_KEY={secret}\nhttps://me:{'p' * 9}@example.org/x\n")
        saved = self.call(
            *("evidence", self.record, "--criterion", "works", "--revision", self.base, "--result", "pass"),
            *("--ran", f"run --token={secret}", "--file", log),
        )
        shutil.rmtree(self.root / "topic")
        text = (self.record / "evidence" / saved["file"]).read_text()
        self.assertNotIn(secret, text + json.dumps(saved))
        self.assertNotIn("p" * 9, text)
        self.assertIn("ok\n", text)
        self.assertNotIn("warning", self.call("show", self.record)["evidence"][0])
        (self.record / "evidence" / saved["file"]).write_text("changed")
        self.assertIn("missing or changed", self.call("show", self.record)["evidence"][0]["warning"])

    def test_credential_shapes(self):
        secrets = (
            "AWS_SECRET_ACCESS_KEY=abc/def+1 SECRET_KEY=hunter2 --password hunter2 --api-key 'two words' "
            "Authorization: Basic dXNlcjpw sk_live_abcdefgh12 glpat-abcdefgh12 npm_abcdefghijklmnop1 "
            "AIzaSyabcdefghijklmnopqrstu https://tokenvalue@host/x postgres://user:pw123456@host/d "
            'password: "two words" {"token": "abc"} Bearer abcdefghijklmnop curl -u bob:hunter22 x\n'
            'Cookie: session=abcdefgh1\npassword: correct horse battery\n{"secret": "a\\" abcdefgh"}'
            '`--password hunter22` (--password hunter22) "args": "--token abcd1234" sk-admin-abcdefg1h'
        )
        left = delivery.redact(secrets)
        for word in [
            "abc/def",
            "hunter2",
            "words",
            "dXNlc",
            "abcdefgh",
            "AIza",
            "tokenvalue",
            "pw123456",
            "abc",
            "horse",
            "battery",
        ]:
            self.assertNotIn(word, left)
        kept = "input_tokens: 512, ssh://git@host/x, commit 0123456789abcdef0123456789abcdef01234567, 9 passed"
        self.assertEqual(delivery.redact(kept), kept)
        for kept in (
            "Fix the auth-token refresh bug",
            "pytest tests/test-secret tests/b.py",
            "/work/sk-learn-fixes/a.py",
            "refs/heads/pk-rotation-fix",
            "docker run -u 1000:1000 --user 1000:1000 --user-data-dir=C:/tmp x",
        ):
            self.assertEqual(delivery.redact(kept), kept)
        self.start()
        self.plan("service", "postgres://user:pw123456@host/d")
        found = self.call("revisions", "--base", self.base, "--head", self.base, *self.remote(), status=3)
        self.assertNotIn("pw123456", json.dumps(found) + json.dumps(self.call("show", self.record)))

    def remote(self):
        return ("--remote", "file://user:pw123456@/nowhere", "--remote-ref", "main")

    def test_evidence_needs_an_exact_revision(self):
        self.start()
        fixed = ("--criterion", "x", "--ran", "x", "--result", "gap")
        self.refused("full commit ID", "evidence", self.record, "--revision", "main", *fixed)


class Revisions(Delivery):
    def setUp(self):
        super().setUp()
        self.git("switch", "-q", "-c", "topic")
        self.head = self.commit("change", new="x")
        self.git("switch", "-q", "main")

    def check(self, *extra, status=0, base=None, head=None):
        return self.call("revisions", "--base", base or self.base, "--head", head or self.head, *extra, status=status)

    def test_matching_revisions(self):
        self.git("worktree", "add", "-q", str(self.root / "wt"), "topic")
        found = self.check("--target", "main", "--branch", "topic", "--worktree", self.root / "wt")
        self.assertEqual((found["verdict"], found["differs"], found["unknown"]), ("matches", [], []))

    def test_drift_is_named(self):
        self.git("worktree", "add", "-q", str(self.root / "wt"), "topic")
        (self.root / "wt/new").write_text("edited")
        self.assertIn("uncommitted", self.check("--worktree", self.root / "wt", status=1)["differs"][0])
        self.commit("target moved")
        self.assertIn("main advanced", self.check("--target", "main", status=1)["differs"][0])
        self.git("update-ref", "refs/heads/topic", self.git("commit-tree", f"{self.base}^{{tree}}", "-m", "other"))
        self.assertIn("topic was replaced", self.check("--branch", "topic", status=1)["differs"][0])
        unrelated = self.git("rev-parse", "topic")
        self.assertIn("does not contain the base", self.check(head=unrelated, status=1)["differs"][0])

    def test_what_cannot_be_known_is_said(self):
        self.assertIn("does not exist here", self.check("--branch", "gone", status=3)["unknown"][0])
        self.assertIn("not in this repository", self.check(head="0" * 40, status=3)["unknown"][0])
        self.git("clone", "-q", "--depth=1", f"file://{self.repo}", str(self.root / "shallow"))
        tip = self.git("rev-parse", "HEAD", cwd=self.root / "shallow")
        found = self.call("revisions", "--base", tip, "--head", tip, repo=self.root / "shallow", status=3)
        self.assertIn("shallow", found["unknown"][0])
        self.assertIn(
            "full commit ID", self.call("revisions", "--base", "main", "--head", "topic", status=1)["refused"]
        )

    def test_an_integration_shows_its_parents(self):
        self.git("switch", "-q", "--detach", "main")
        self.commit("ahead")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "topic")
        merged = self.git("rev-parse", "HEAD")
        found = self.check("--integration", merged, status=3)
        self.assertIn(self.head, found["facts"]["parents"])
        self.assertIn("doesn't have the base and head as parents", found["unknown"][0])

    def test_a_remote_is_read_only_when_asked(self):
        self.git("init", "-q", "--bare", str(self.root / "origin.git"))
        self.git("remote", "add", "origin", str(self.root / "origin.git"))
        self.git("push", "-q", "origin", "topic")
        remote = ("--remote", "origin", "--remote-ref")
        self.assertIn("Say which commit", self.check(*remote, "topic", status=3)["unknown"][0])
        self.check(*remote, f"refs/heads/topic={self.head}")
        self.assertIn("and not", self.check(*remote, f"topic={self.base}", status=1)["differs"][0])
        self.git("push", "-q", "origin", "main")
        self.check(*remote, "main", "--target", "origin/main")
        found = self.check(*remote, "topic", "--branch", "topic")
        self.assertEqual(found["facts"]["remote"], {"refs/heads/topic": self.head})
        self.assertIn(
            "is not on origin", self.check("--remote", "origin", "--remote-ref", "no", status=3)["unknown"][0]
        )
        self.assertIn("could not be read", self.check("--remote", "gone", "--remote-ref", "no", status=3)["unknown"][0])

    def test_filters_are_not_run(self):
        self.git("config", "filter.x.clean", f"touch {self.root}/ran; cat")
        (self.repo / ".git/info/attributes").write_text("* filter=x\n")
        found = self.check("--worktree", self.repo, status=1)
        self.assertIn("its own Git filters", found["unknown"][0])
        self.assertFalse((self.root / "ran").exists())


if __name__ == "__main__":
    unittest.main()
