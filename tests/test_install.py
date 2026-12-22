"""Exercise the real installer under temporary homes, without touching user skills."""

import contextlib
import errno
import io
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import install

ROOT = Path(install.__file__).resolve().parent
CHAINS = {
    "start-task": ["start-task"],
    "panel": ["panel"],
    "prune": ["prune"],
    "deliver": ["panel", "prune", "deliver"],
    "coordinate": ["panel", "prune", "deliver", "coordinate"],
    "deps": ["panel", "prune", "deliver", "coordinate", "deps"],
    "triage": ["triage"],
    "reconcile": ["reconcile"],
    "backlog": ["reconcile", "backlog"],
    "coverage": ["triage", "panel", "prune", "deliver", "coordinate", "ci", "wrap", "coverage"],
    "ci": ["panel", "prune", "deliver", "coordinate", "ci"],
    "ready": ["ready"],
    "design": ["panel", "design"],
    "retro": ["retro"],
    "wrap": ["prune", "wrap"],
    "release": ["panel", "prune", "deliver", "release"],
    "do-the-things": [
        "reconcile",
        "triage",
        "panel",
        "prune",
        "deliver",
        "coordinate",
        "wrap",
        "backlog",
        "design",
        "ci",
        "coverage",
        "do-the-things",
    ],
}


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home / "checkout with spaces"
        self.dest = self.home / ".agents" / "skills"
        self.claude_dest = self.home / ".claude" / "skills"
        self.antigravity_dest = self.home / ".gemini" / "config" / "skills"
        shutil.copytree(ROOT / "skills", self.repo / "skills")
        shutil.copy2(ROOT / "install.py", self.repo)

    def installer_env(self, **extra):
        """Return the environment for an installer run under the temporary home, with extra variables added.

        Apple's Python (/usr/bin/python3 from the Command Line Tools) writes bytecode under
        ~/Library/Caches. That would put files in the temporary home, which some tests expect to
        hold only what the installer creates, so bytecode writing is turned off."""
        return {**os.environ, "HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1", **extra}

    def cli(self, *args, ok=True, cwd=None, repo=None):
        """Run a checkout's installer under the temporary home and return its combined output."""
        result = subprocess.run(
            [sys.executable, str((repo or self.repo) / "install.py"), *args],
            env=self.installer_env(),
            cwd=cwd or self.home,
            capture_output=True,
            text=True,
            check=False,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode == 0, ok, output)
        if ok:
            self.assertEqual(result.stderr, "")
        else:
            # Every refusal should be a handled message, not a traceback.
            self.assertNotIn("Traceback", result.stderr)
            self.assertRegex(result.stderr, r"(?m)^(Installation stopped\. |usage: )")
        return output

    def refused(self, *args, message):
        """Expect the same refusal with and without --dry-run."""
        for flags in ([], ["--dry-run"]):
            with self.subTest(flags=flags):
                self.assertIn(message, self.cli(*args, *flags, ok=False))

    def run_main(self, *args, env=None):
        """Call main() in this process with the changes in env made to the environment, by default
        HOME set to the temporary home. Return its exit code, standard output and standard error."""
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.dict(os.environ, {"HOME": str(self.home)} if env is None else env),
            patch.object(sys, "argv", ["install.py", *args]),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = install.main()
        return code, stdout.getvalue(), stderr.getvalue()

    def before(self, method, action):
        """Patch a Path method, such as Path.symlink_to, to call action(path) first."""

        def patched(path, *args, **kwargs):
            action(path)
            return method(path, *args, **kwargs)

        return patch.object(Path, method.__name__, patched)

    def deny(self, method, denied):
        """Patch a Path method to fail with Permission denied for each path where denied(path) is true."""

        def refuse(path):
            if denied(path):
                raise PermissionError(13, "Permission denied", str(path))

        return self.before(method, refuse)

    def run_with_streams(self, *args, stdout, stderr=subprocess.PIPE, unbuffered=False):
        """Run the copied checkout's installer under the temporary home with the given output
        streams. Its output is buffered unless unbuffered is true, whatever PYTHONUNBUFFERED is
        set to here."""
        env = self.installer_env()
        env.pop("PYTHONUNBUFFERED", None)
        if unbuffered:
            env["PYTHONUNBUFFERED"] = "1"
        return subprocess.run(
            [sys.executable, str(self.repo / "install.py"), *args],
            stdout=stdout,
            stderr=stderr,
            text=True,
            env=env,
            cwd=self.home,
            check=False,
        )

    def unsearchable(self, folder):
        """Patch os.stat, os.lstat and os.access as if an ordinary user could not open folder."""
        real_access = os.access

        def below(path):
            return isinstance(path, (str, os.PathLike)) and folder in Path(path).parents

        def guarded(real):
            def call(path, *args, **kwargs):
                if below(path):
                    raise PermissionError(13, "Permission denied", str(path))
                return real(path, *args, **kwargs)

            return call

        def access(path, mode, *args, **kwargs):
            return path != folder and not below(path) and real_access(path, mode, *args, **kwargs)

        return patch.multiple(install.os, stat=guarded(os.stat), lstat=guarded(os.lstat), access=access)

    def run_install(self, selected, destinations, dry_run=False):
        """Call install() in this process with install.SKILLS, the real checkout unless patched, as
        the source. Return what it printed."""
        with contextlib.redirect_stdout(io.StringIO()) as output:
            install.install(selected, destinations, dry_run)
        return output.getvalue()

    def assertLine(self, output, label, text):
        """Check for an output line however its label is padded."""
        self.assertRegex(output, rf"(?m)^{label}\s+{re.escape(str(text))}")

    def assertLinked(self, folder, names, skills=None):
        skills = skills or self.repo / "skills"
        self.assertEqual({p.name for p in folder.iterdir()}, set(names))
        for name in names:
            self.assertTrue((folder / name).is_symlink())
            self.assertEqual((folder / name).resolve(), skills / name)

    def test_every_selection_resolves_once_in_dependency_order(self):
        # Exhaust the selection space in memory. Exercise filesystem behavior separately.
        for n in range(1, len(CHAINS) + 1):
            for names in itertools.combinations(CHAINS, n):
                want = set().union(*(CHAINS[name] for name in names))
                order = install.installation_order(names)
                self.assertCountEqual(order, want)
                for name in order:
                    for required in install.REQUIRES[name]:
                        self.assertLess(order.index(required), order.index(name))

    def test_links_and_repeat(self):
        selections = [(name,) for name in CHAINS] + [
            ("deliver", "coordinate", "wrap"),
            ("design", "ci", "release", "ready"),
        ]
        for names in selections:
            with self.subTest(names=names):
                want = set().union(*(CHAINS[name] for name in names))
                self.cli(*names)
                self.cli(*reversed(names))
                self.assertEqual({p.name for p in self.dest.iterdir()}, want)
                for name in want:
                    link = self.dest / name
                    self.assertTrue(link.is_symlink())
                    self.assertEqual(link.resolve(), self.repo / "skills" / name)
                    link.unlink()

    def test_default_preview_and_order(self):
        self.assertIn("Would link", self.cli("--dry-run"))
        self.assertFalse(self.dest.parent.exists())
        self.cli()
        self.assertEqual({p.name for p in self.dest.iterdir()}, set(CHAINS))
        for name, order in CHAINS.items():
            self.assertEqual(install.installation_order([name, name]), order)

    def test_invalid_or_missing_dependency_writes_nothing(self):
        self.assertIn("Unknown skill", self.cli("panel", "../deliver", ok=False))
        (self.repo / "skills/deliver/SKILL.md").unlink()
        self.assertIn("deliver/SKILL.md", self.cli("deps", ok=False))
        self.assertFalse(self.dest.parent.exists())

    def test_unreadable_or_unversioned_skill_file_writes_nothing(self):
        file = self.repo / "skills/panel/SKILL.md"
        text = file.read_bytes()
        file.write_bytes(text + b"\xff")
        self.refused("deliver", message=f"Cannot read {file} as UTF-8")
        file.write_bytes(re.sub(rb'(?m)^  workflow-version: "[0-9]+"\n', b"", text))
        self.refused("deliver", message=f"Missing workflow version in {file}")
        self.assertFalse(self.dest.parent.exists())

    def test_skill_file_that_cannot_be_checked_is_not_called_missing(self):
        agents = self.repo / "skills/panel/agents"
        file = agents / "openai.yaml"
        missing = re.escape(f"Expected a regular file in this checkout at {file}")
        with patch.object(install, "SKILLS", self.repo / "skills"):
            # Root can open every folder, so stand in for an ordinary user who cannot.
            with (
                self.unsearchable(agents),
                self.assertRaisesRegex(
                    ValueError,
                    re.escape(
                        f"Cannot check {file} in this checkout: Permission denied. "
                        "Make sure you can cd into every folder above it. Nothing changed."
                    ),
                ),
            ):
                self.run_install(["panel"], [self.dest])
            # Other errors get no advice about folders.
            real_stat = os.stat

            def failing_stat(path, *args, **kwargs):
                if path == file:
                    raise OSError(errno.EIO, "Input/output error", str(path))
                return real_stat(path, *args, **kwargs)

            with (
                patch.object(install.os, "stat", failing_stat),
                self.assertRaisesRegex(
                    ValueError, re.escape(f"Cannot check {file} in this checkout: Input/output error. Nothing changed.")
                ),
            ):
                self.run_install(["panel"], [self.dest])
            # A missing file, a file where a folder should be, or a link that loops leaves no file to check.
            file.unlink()
            with self.assertRaisesRegex(ValueError, missing):
                self.run_install(["panel"], [self.dest])
            shutil.rmtree(agents)
            agents.write_text("")
            with self.assertRaisesRegex(ValueError, missing):
                self.run_install(["panel"], [self.dest])
            agents.unlink()
            agents.mkdir()
            file.symlink_to(file)
            with self.assertRaisesRegex(ValueError, missing):
                self.run_install(["panel"], [self.dest])
        self.assertFalse(self.dest.exists())

    def test_missing_shared_cleanup_blocks_dependents_but_not_standalone(self):
        (self.repo / "skills/prune/SKILL.md").unlink()
        for name in ("deliver", "wrap", "coordinate", "deps", "ci", "coverage", "release", "do-the-things"):
            self.assertIn("prune/SKILL.md", self.cli(name, ok=False))
            self.assertFalse(self.dest.exists())
        self.cli("triage", "reconcile", "ready")
        self.assertEqual({p.name for p in self.dest.iterdir()}, {"triage", "reconcile", "ready"})

    def test_backlog_requires_matching_tracker_instructions(self):
        sibling = self.repo / "skills/reconcile/SKILL.md"
        heading = "Apply only authorized tracker changes"
        anchor = heading.lower().replace(" ", "-")
        self.assertIn(f"## {heading}\n", sibling.read_text())
        self.assertIn(f"](../reconcile/SKILL.md#{anchor})", (self.repo / "skills/backlog/SKILL.md").read_text())
        sibling.write_text(re.sub(r'workflow-version: "[0-9]+"', 'workflow-version: "999999"', sibling.read_text()))
        self.assertIn("Incompatible workflow version", self.cli("backlog", ok=False))
        self.assertFalse(self.dest.exists())
        self.cli("triage")

    def test_do_the_things_preflights_support_before_upgrading_links(self):
        self.cli("reconcile", "triage", "coordinate", "wrap")
        old = set(self.dest.iterdir())
        for name in ("backlog", "design", "coverage", "ci"):
            with self.subTest(name=name):
                sibling = self.repo / "skills" / name / "SKILL.md"
                original = sibling.read_text()
                sibling.unlink()
                self.assertIn(f"{name}/SKILL.md", self.cli("do-the-things", ok=False))
                self.assertEqual(set(self.dest.iterdir()), old)
                sibling.write_text(original)
        self.cli("do-the-things")
        self.assertEqual({p.name for p in self.dest.iterdir()}, set(CHAINS["do-the-things"]))

    def test_deliver_preflights_physical_prune_helper(self):
        relative = Path("prune/scripts/delete_local.py")
        helper = self.repo / "skills" / relative
        outside = self.home / helper.name
        helper.rename(outside)

        def rejected(reason):
            with self.subTest(reason=reason):
                self.refused("deliver", message=str(relative))
                self.assertFalse(self.dest.parent.exists())

        rejected("missing")
        helper.mkdir()
        rejected("directory")
        helper.rmdir()
        helper.symlink_to(outside)
        rejected("redirected file")
        helper.unlink()
        outside.rename(helper)
        scripts = self.home / "scripts"
        helper.parent.rename(scripts)
        helper.parent.symlink_to(scripts, target_is_directory=True)
        rejected("redirected directory")
        helper.parent.unlink()
        scripts.rename(helper.parent)
        self.assertIn("Would link", self.cli("deliver", "--dry-run"))
        self.assertFalse(self.dest.parent.exists())
        self.cli("deliver")
        self.assertEqual((self.dest / relative).resolve(strict=True), helper)
        helper.rename(outside)
        self.assertIn(str(relative), self.cli("deliver", ok=False))
        self.cli("panel")

    def test_every_helper_must_match_its_checksum(self):
        for name, helpers in install.HELPERS.items():
            sums = self.repo / "skills" / name / "scripts/SHA256SUMS"
            for helper in helpers:
                file = sums.with_name(helper)
                original = file.read_bytes()
                for reason, change in (("tampered", original + b"\n"), ("truncated", original[:-100])):
                    with self.subTest(helper=helper, reason=reason):
                        file.write_bytes(change)
                        self.refused("deliver", message=f"{file} does not match its line in SHA256SUMS")
                file.write_bytes(original)
            listed = sums.read_text()
            with self.subTest(list=name):
                sums.write_text("")
                self.refused("deliver", message="does not match its line")
                sums.unlink()
                self.refused("deliver", message=f"Expected a regular file in this checkout at {sums}")
            sums.write_text(listed)
        self.assertFalse(self.dest.exists())
        self.cli("deliver")

    def test_upgrade_from_standalone_coverage_preserves_link_and_adds_helpers(self):
        self.dest.mkdir(parents=True)
        entry = self.dest / "coverage"
        relative = os.path.relpath(self.repo / "skills/coverage", self.dest)
        entry.symlink_to(relative)
        self.cli("coverage")
        self.assertEqual(os.readlink(entry), relative)
        self.assertEqual({p.name for p in self.dest.iterdir()}, set(CHAINS["coverage"]))
        for name in CHAINS["coverage"]:
            self.assertTrue((self.dest / name).samefile(self.repo / "skills" / name))

    def test_existing_directory_blocks_entire_request(self):
        old = self.dest / "deps"
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("customized")
        self.refused(message="Existing installation")
        self.assertEqual(list(self.dest.iterdir()), [old])
        self.assertEqual((old / "SKILL.md").read_text(), "customized")
        self.assertEqual(list(old.iterdir()), [old / "SKILL.md"])

    def test_version_two_prune_blocks_delivery_before_linking(self):
        file = self.repo / "skills/prune/SKILL.md"
        file.write_text(re.sub(r'workflow-version: "[0-9]+"', 'workflow-version: "2"', file.read_text()))
        self.refused("deliver", message="Incompatible")
        self.assertFalse(self.dest.parent.exists())

    def test_incompatible_sibling_blocks_before_linking(self):
        file = self.repo / "skills/deliver/SKILL.md"
        file.write_text(re.sub(r'workflow-version: "[0-9]+"', 'workflow-version: "999999"', file.read_text()))
        self.assertIn("Incompatible", self.cli("deps", ok=False))
        self.assertFalse(self.dest.parent.exists())

    def test_upgrade_from_single_link_and_physical_sibling_resolution(self):
        self.dest.mkdir(parents=True)
        entry = self.dest / "coordinate"
        entry.symlink_to(self.repo / "skills/coordinate")
        self.cli("coordinate")
        self.assertTrue((self.dest / "deliver").is_symlink())
        self.assertTrue((self.dest / "panel").is_symlink())
        self.assertTrue((self.dest / "prune").is_symlink())
        file = (entry / "SKILL.md").resolve()
        self.assertEqual(file, self.repo / "skills/coordinate/SKILL.md")
        pending = [file]
        visited = set()
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            for link in re.findall(r"\]\((\.\./[\w-]+/SKILL\.md)(?:#[\w-]+)?\)", current.read_text()):
                pending.append((current.parent / link).resolve(strict=True))
        self.assertEqual(visited, {self.repo / "skills" / name / "SKILL.md" for name in CHAINS["coordinate"]})

    def test_dangling_foreign_and_equivalent_links(self):
        self.dest.mkdir(parents=True)
        link = self.dest / "panel"
        for target in [self.home / "missing", ROOT / "skills/panel"]:
            link.symlink_to(target)
            self.assertIn(f"\n  {link}, which links to {target}\n", self.cli("deliver", ok=False))
            self.assertEqual(os.readlink(link), str(target))
            link.unlink()
        relative = os.path.relpath(self.repo / "skills/panel", self.dest)
        link.symlink_to(relative)
        self.assertIn("Already linked", self.cli("deliver"))
        self.assertEqual(os.readlink(link), relative)

    @unittest.skipUnless(shutil.which("find"), "find is not installed")
    def test_readme_uninstall_command_removes_only_this_checkouts_links(self):
        # The README's uninstall command matches links by their target text, so it relies on the
        # installer writing absolute, resolved targets into this checkout.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        (command,) = re.findall(r"(?m)^find .* -delete$", readme)
        # A skills folder may itself be a link to a folder elsewhere.
        extra = self.home / "extra skills"
        (self.home / "real extra skills").mkdir()
        extra.symlink_to(self.home / "real extra skills")
        self.cli("--agent", "all", "--into", str(extra))
        # The README says to add each --into folder to the list.
        command = command.replace(" -maxdepth", f' "{extra}" -maxdepth', 1)
        folders = [self.dest, self.claude_dest, self.antigravity_dest, extra]
        installed = {folder / name for folder in folders for name in CHAINS}
        other = self.home / "other checkout" / "skills" / "panel"
        other.mkdir(parents=True)
        kept = [self.dest / "other", self.claude_dest / "mine", self.claude_dest / "notes"]
        kept[0].symlink_to(other)
        kept[1].mkdir()
        kept[2].symlink_to("mine")

        def run(text):
            result = subprocess.run(
                ["sh", "-c", text], cwd=self.repo, env=self.installer_env(), capture_output=True, text=True, check=False
            )
            # Every listed folder exists here, so find should neither fail nor complain.
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            return result.stdout

        preview = run(command.replace(" -delete", ""))
        self.assertEqual({Path(line) for line in preview.splitlines()}, installed)
        self.assertTrue(all(os.path.islink(link) for link in installed))
        self.assertEqual({Path(line) for line in run(command).splitlines()}, installed)
        self.assertFalse(any(os.path.lexists(link) for link in installed))
        self.assertTrue(all(os.path.lexists(path) for path in kept))
        self.assertTrue(all(folder.is_dir() for folder in folders))
        self.assertTrue(extra.is_symlink())
        self.assertTrue((self.repo / "skills" / "deliver" / "SKILL.md").is_file())

    def test_blocked_destination_and_ancestor_fail_in_both_modes(self):
        self.dest.parent.mkdir()
        for path in [self.dest, self.dest.parent]:
            if path.is_dir():
                path.rmdir()
            for target in [None, self.home / "missing", path]:
                with self.subTest(path=path, target=target):
                    if target is None:
                        path.write_text("keep")
                    else:
                        path.symlink_to(target)
                    where = "" if target is None else f", which links to {target}"
                    self.refused("deliver", message=f"Expected a usable directory at {path}{where}. Nothing changed.")
                    if target is None:
                        self.assertEqual(path.read_text(), "keep")
                    else:
                        self.assertEqual(os.readlink(path), str(target))
                    path.unlink()

    def test_linked_destination_directory_is_supported(self):
        actual = self.home / "shared skills"
        actual.mkdir()
        self.dest.parent.mkdir()
        self.dest.symlink_to(actual, target_is_directory=True)
        self.cli("--dry-run", "panel")
        self.assertEqual(list(actual.iterdir()), [])
        self.cli("panel")
        self.assertEqual((actual / "panel").resolve(), self.repo / "skills/panel")

    def test_equivalent_spelling_on_case_insensitive_filesystem(self):
        alternate = self.repo.with_name(self.repo.name.upper())
        if not alternate.exists() or not alternate.samefile(self.repo):
            self.skipTest("Case-sensitive filesystem")
        self.dest.mkdir(parents=True)
        existing = self.dest / "deliver"
        existing.symlink_to(alternate / "skills/deliver")
        self.assertIn("Already linked", self.cli("deliver"))
        self.assertEqual(os.readlink(existing), str(alternate / "skills/deliver"))
        self.assertTrue((self.dest / "panel").samefile(self.repo / "skills/panel"))

    def test_late_conflict_cannot_overwrite_or_nest(self):
        # Something appears at a link's path between the checks and the write.
        panel = self.dest / "panel"
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        with self.before(Path.symlink_to, Path.mkdir), self.assertRaises(OSError) as caught:
            self.run_install(["panel"], [self.dest])
        self.assertIsInstance(caught.exception.__cause__, FileExistsError)
        self.assertEqual(list(panel.iterdir()), [])
        panel.rmdir()
        with (
            self.before(Path.symlink_to, lambda link: os.symlink(elsewhere, link)),
            self.assertRaises(OSError) as caught,
        ):
            self.run_install(["panel"], [self.dest])
        self.assertIsInstance(caught.exception.__cause__, FileExistsError)
        self.assertEqual(os.readlink(panel), str(elsewhere))
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_detected_agents_get_their_own_folders(self):
        self.claude_dest.parent.mkdir()
        self.antigravity_dest.parent.mkdir(parents=True)
        output = self.cli("deliver")
        for folder in [self.dest, self.claude_dest, self.antigravity_dest]:
            self.assertLine(output, "Skills folder", folder)
            self.assertLinked(folder, CHAINS["deliver"])
        self.assertIn("Claude Code detected; skip with --no-detect", output)
        self.assertIn("Antigravity detected; skip with --no-detect", output)
        self.assertIn("Already linked", self.cli("deliver"))

    def test_legacy_antigravity_folder_is_detected(self):
        (self.home / ".gemini" / "antigravity").mkdir(parents=True)
        self.cli("panel")
        self.assertLinked(self.antigravity_dest, ["panel"])

    def test_undetected_agents_are_skipped_unless_requested(self):
        (self.home / ".gemini").mkdir()
        self.cli("panel")
        self.assertLinked(self.dest, ["panel"])
        self.assertFalse(self.claude_dest.parent.exists())
        self.assertFalse(self.antigravity_dest.parent.exists())
        self.cli("panel", "--agent", "claude")
        self.assertLinked(self.claude_dest, ["panel"])
        self.assertFalse(self.antigravity_dest.parent.exists())
        self.cli("--agent", "all", "panel")
        self.assertLinked(self.antigravity_dest, ["panel"])

    def test_requested_agent_is_not_labelled_detected(self):
        self.claude_dest.parent.mkdir()
        output = self.cli("--agent", "claude", "panel")
        self.assertLine(output, "Skills folder", self.claude_dest)
        self.assertNotIn("detected", output)
        self.assertLinked(self.claude_dest, ["panel"])

    def test_extra_folders_for_other_agents(self):
        work = self.home / "work"
        work.mkdir()
        self.cli("panel", "--into", "~/other agent/skills", "--into", "relative/skills", cwd=work)
        self.assertLinked(self.home / "other agent/skills", ["panel"])
        self.assertLinked(work / "relative/skills", ["panel"])
        self.assertFalse((self.home / "relative").exists())
        self.assertLinked(self.dest, ["panel"])

    def test_every_agent_and_extra_folder_on_a_fresh_home(self):
        self.cli("--agent", "claude", "--agent", "antigravity", "--into", "~/x/skills", "panel")
        for folder in [self.dest, self.claude_dest, self.antigravity_dest, self.home / "x/skills"]:
            self.assertLinked(folder, ["panel"])

    def test_invalid_extra_folders_write_nothing(self):
        (self.home / "checkout link").symlink_to(self.repo, target_is_directory=True)
        cases = {
            "": "--into needs a folder path",
            "  ": "--into needs a folder path",
            "~no-such-user-for-codepail/skills": "Cannot find the home folder named in --into",
            str(self.repo / "skills/panel/extra"): "is inside this checkout's skills folder",
            str(self.repo / "skills/new"): "is inside this checkout's skills folder",
            str(self.home / "checkout link/skills/new"): "is inside this checkout's skills folder",
            "~/.agents/skills/panel/extra": f"is inside {self.dest}",
        }
        before = sorted(self.home.rglob("*"))
        for value, message in cases.items():
            with self.subTest(value=value):
                self.refused("--into", value, "panel", message=message)
                self.assertEqual(sorted(self.home.rglob("*")), before)
        # A mistake here would write at the top of the disk, so only preview it.
        self.assertIn(f"{self.dest} is inside /", self.cli("--dry-run", "--into", "/", "panel", ok=False))

    def test_folders_that_only_share_a_prefix_are_separate(self):
        beside = Path(f"{self.repo}-other/skills")
        self.cli("panel", "--into", str(beside), "--into", "~/.agents/skills-work")
        for folder in [self.dest, beside, self.home / ".agents/skills-work"]:
            self.assertLinked(folder, ["panel"])

    def test_dot_dot_in_an_extra_folder_is_resolved_by_name(self):
        # Through the link to panel, this path would lead into the checkout's skills folder.
        first = self.home / "a/b/my-skills"
        self.cli("panel", "--into", str(first), "--into", f"{first}/panel/../../skills/panel/extra")
        self.assertLinked(first, ["panel"])
        self.assertLinked(self.home / "a/b/skills/panel/extra", ["panel"])
        self.assertEqual(sorted(p.name for p in (self.repo / "skills/panel").iterdir()), ["SKILL.md", "agents"])

    def test_folder_that_would_pass_through_a_new_link_is_refused(self):
        # Calling install() directly skips the .. resolution in skill_folders(), so .. stands in
        # for letter case on a case-insensitive disk, which can hide the same nesting from the
        # checks before writing.
        first = self.home / "a/b/my-skills"
        skills = self.repo / "skills"
        before = sorted(skills.rglob("*"))
        message = re.escape(f"through a link added after the run began. Links made before this remain: 1 in {first}.")
        with patch.object(install, "SKILLS", skills), self.assertRaisesRegex(ValueError, message):
            self.run_install(["panel"], [first, Path(f"{first}/panel/../../skills/panel/extra")])
        self.assertEqual(sorted(skills.rglob("*")), before)
        self.assertLinked(first, ["panel"])
        # Another process could change a folder's path after the checks, before any link is made.
        moved = lambda destinations: dict.fromkeys(destinations, Path("/elsewhere"))
        with patch.object(install, "checked_destinations", moved), self.assertRaises(ValueError) as caught:
            self.run_install(["triage"], [first])
        self.assertIn("through a link added after the run began. No links were made.", str(caught.exception))
        self.assertNotIn("remain", str(caught.exception))
        self.assertLinked(first, ["panel"])

    def test_checkout_at_the_shared_folder_links_beside_its_skills(self):
        # A clone at ~/.agents/skills installed this way before agent folders were added.
        shutil.copytree(self.repo, self.dest)
        self.cli("panel", repo=self.dest)
        self.assertTrue((self.dest / "panel").is_symlink())
        self.assertEqual((self.dest / "panel").resolve(), self.dest / "skills/panel")

    def test_agent_folder_linked_to_a_checkout_at_the_shared_folder(self):
        shutil.copytree(self.repo, self.dest)
        self.claude_dest.parent.mkdir()
        self.claude_dest.symlink_to(self.dest / "skills", target_is_directory=True)
        output = self.cli("panel", repo=self.dest)
        self.assertLine(output, "Already linked", self.claude_dest / "panel")
        self.assertEqual((self.dest / "panel").resolve(), self.dest / "skills/panel")

    def test_spellings_realpath_keeps_still_reach_the_skills_folder(self):
        # On a case-insensitive disk realpath keeps the letter case typed. Here a symlinked
        # spelling stands in, with realpath patched to resolve nothing.
        alias = self.home / "checkout link"
        alias.symlink_to(self.repo, target_is_directory=True)
        skills = self.repo / "skills"
        before = sorted(skills.rglob("*"))
        with (
            patch.object(install, "SKILLS", skills),
            patch.object(install.os.path, "realpath", lambda path, **kwargs: os.path.abspath(path)),
        ):
            with self.assertRaisesRegex(ValueError, "is inside this checkout's skills folder"):
                self.run_install(["panel"], [self.dest, alias / "skills/panel/extra"])
            self.assertLine(self.run_install(["panel"], [alias / "skills"]), "Already linked", alias / "skills/panel")
        self.assertEqual(sorted(skills.rglob("*")), before)

    def test_letter_case_cannot_reach_inside_the_skills_folder(self):
        alternate = self.repo.with_name(self.repo.name.upper())
        if not alternate.exists() or not alternate.samefile(self.repo):
            self.skipTest("Case-sensitive filesystem")
        self.refused(
            "--into", str(alternate / "skills/panel/extra"), "panel", message="is inside this checkout's skills folder"
        )
        self.assertEqual(sorted(p.name for p in (self.repo / "skills/panel").iterdir()), ["SKILL.md", "agents"])

    def test_checkout_whose_skills_folder_is_the_shared_folder_counts_as_installed(self):
        shutil.copytree(self.repo, self.dest.parent)
        self.assertLine(self.cli("panel", repo=self.dest.parent), "Already linked", self.dest / "panel")
        self.assertFalse((self.dest / "panel").is_symlink())

    def test_agent_folder_linked_to_this_checkout_counts_as_installed(self):
        self.claude_dest.parent.mkdir()
        self.claude_dest.symlink_to(self.repo / "skills", target_is_directory=True)
        output = self.cli("panel")
        self.assertLine(output, "Already linked", self.claude_dest / "panel")
        self.assertLinked(self.dest, ["panel"])
        self.assertTrue((self.repo / "skills/panel/SKILL.md").is_file())

    def test_detected_folders_can_be_skipped(self):
        mine = self.claude_dest / "deliver"
        mine.mkdir(parents=True)
        output = self.cli("deliver", ok=False)
        self.assertIn("Claude Code detected; skip with --no-detect", output)
        self.assertFalse(self.dest.exists())
        self.cli("--no-detect", "deliver")
        self.assertLinked(self.dest, CHAINS["deliver"])
        self.assertEqual(list(self.claude_dest.iterdir()), [mine])
        self.assertIn("Existing installation", self.cli("--no-detect", "--agent", "claude", "deliver", ok=False))

    def test_settings_file_is_not_an_agent(self):
        (self.home / ".claude").write_text("not a folder")
        (self.home / ".gemini").write_text("not a folder")
        output = self.cli("panel")
        self.assertNotIn("detected", output)
        self.assertNotIn("Skipped folder", output)
        self.assertLinked(self.dest, ["panel"])
        self.assertEqual((self.home / ".claude").read_text(), "not a folder")

    def test_settings_link_that_leads_nowhere_is_not_an_agent(self):
        claude, gemini = self.claude_dest.parent, self.home / ".gemini"
        claude.symlink_to(claude)
        gemini.symlink_to(self.home / "missing")
        self.assertEqual(install.detect_agents(self.home), ([], {}))

    def test_linked_settings_folder_is_detected(self):
        dotfiles = self.home / "dotfiles/claude"
        dotfiles.mkdir(parents=True)
        self.claude_dest.parent.symlink_to(dotfiles, target_is_directory=True)
        self.assertIn("Claude Code detected", self.cli("panel"))
        self.assertLinked(dotfiles / "skills", ["panel"])

    @unittest.skipIf(os.geteuid() == 0, "Permissions do not apply to root")
    def test_unreadable_settings_folder_is_skipped_with_a_note(self):
        claude, gemini = self.claude_dest.parent, self.home / ".gemini"
        claude.mkdir()
        (gemini / "config").mkdir(parents=True)
        for folder in (claude, gemini):
            folder.chmod(0)
            self.addCleanup(folder.chmod, 0o700)
        output = self.cli("panel")
        self.assertLine(
            output,
            "Skipped folder",
            f"{self.claude_dest} (cannot read {claude} or a folder above it; fix access, then rerun to include it)",
        )
        self.assertLine(output, "Skipped folder", f"{self.antigravity_dest} (cannot read {gemini / 'config'} or")
        self.assertLinked(self.dest, ["panel"])
        # Asked for explicitly, the folder is refused before anything is written.
        self.assertIn(
            f"because {claude} is not writable", self.cli("--agent", "claude", "--dry-run", "panel", ok=False)
        )

    def test_permission_checks_do_not_depend_on_the_user(self):
        # Root passes most permission checks, so stand in for an ordinary user.
        claude, gemini = self.claude_dest.parent, self.home / ".gemini"
        claude.mkdir()
        (gemini / "config").mkdir(parents=True)
        with self.unsearchable(claude):
            self.assertEqual(install.detect_agents(self.home), (["antigravity"], {"claude": claude}))
            self.assertEqual(install.detect_agents(self.home, skip=["claude"]), (["antigravity"], {}))
            with self.assertRaisesRegex(ValueError, f"because {re.escape(str(claude))} is not writable"):
                self.run_install(["panel"], [self.dest, self.claude_dest], dry_run=True)
            code, output, errors = self.run_main("--dry-run", "panel")
            self.assertEqual(code, 0, errors)
            self.assertLine(
                output,
                "Skipped folder",
                f"{self.claude_dest} (cannot read {claude} or a folder above it; fix access, then rerun to include it)",
            )
            self.assertLine(output, "Would link", self.dest / "panel")
            code, output, errors = self.run_main("--dry-run", "--no-detect", "panel")
            self.assertEqual(code, 0, errors)
            self.assertNotIn("Skipped folder", output)
        self.assertFalse(self.dest.exists())
        # A settings folder inside a folder that cannot be searched may or may not exist.
        with self.unsearchable(gemini):
            self.assertEqual(install.detect_agents(self.home), (["claude"], {"antigravity": gemini / "config"}))
        # Detection and linking need search access, not only read and write access.
        real_access = os.access
        with patch.object(
            install.os, "access", lambda path, mode: not (path == claude and mode & os.X_OK) and real_access(path, mode)
        ):
            self.assertEqual(install.detect_agents(self.home), (["antigravity"], {"claude": claude}))
            with self.assertRaisesRegex(ValueError, f"because {re.escape(str(claude))} is not writable"):
                self.run_install(["panel"], [self.dest, self.claude_dest], dry_run=True)

    def test_any_readable_settings_folder_detects_the_agent(self):
        config, legacy = self.home / ".gemini/config", self.home / ".gemini/antigravity"
        config.mkdir(parents=True)
        legacy.mkdir()
        with self.unsearchable(config):
            self.assertEqual(install.detect_agents(self.home), (["antigravity"], {}))
        config.rmdir()
        with self.unsearchable(legacy):
            self.assertEqual(install.detect_agents(self.home), ([], {"antigravity": legacy}))

    @unittest.skipIf(os.geteuid() == 0, "Permissions do not apply to root")
    def test_unwritable_agent_folder_writes_nothing(self):
        claude = self.claude_dest.parent
        claude.mkdir()
        claude.chmod(0o555)
        self.addCleanup(claude.chmod, 0o755)
        self.refused("panel", message="is not writable")
        self.assertFalse(self.dest.parent.exists())
        self.assertEqual(list(claude.iterdir()), [])

    def test_home_folder_must_be_known_and_a_full_path(self):
        cases = [
            ({"HOME": ""}, {}, "The home folder '' is not a full path"),
            ({"HOME": "relative/home"}, {}, "The home folder 'relative/home' is not a full path"),
            ({}, {"side_effect": KeyError("getpwuid(): uid not found")}, "Cannot find your home folder"),
            ({}, {"return_value": Mock(pw_dir="relative/home")}, "The home folder 'relative/home' is not a full path"),
        ]
        for env, lookup, message in cases:
            with self.subTest(env=env, lookup=lookup), patch.dict(os.environ):
                os.environ.pop("HOME", None)
                with patch.object(install.pwd, "getpwuid", **lookup):
                    code, _, errors = self.run_main("--dry-run", "panel", env=env)
                self.assertEqual(code, 1)
                self.assertIn(f"Installation stopped. {message}", errors)

    def test_dot_dot_in_the_home_folder_is_resolved_by_name(self):
        # Through a link, x/.. would lead to the parent of the folder x links to.
        elsewhere = self.home / "elsewhere/deep"
        elsewhere.mkdir(parents=True)
        (self.home / "x").symlink_to(elsewhere, target_is_directory=True)
        code, _, errors = self.run_main("panel", env={"HOME": f"{self.home}/x/.."})
        self.assertEqual(code, 0, errors)
        self.assertLinked(self.dest, ["panel"], install.SKILLS)
        self.assertFalse((self.home / "elsewhere/.agents").exists())

    def test_relative_extra_folder_needs_the_current_folder(self):
        gone = self.home / "gone"
        gone.mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(gone)
        gone.rmdir()
        code, _, errors = self.run_main("--dry-run", "--into", "relative/skills", "panel")
        self.assertEqual(code, 1)
        self.assertIn("because the current folder no longer exists", errors)

    def test_alias_missed_by_realpath_is_linked_once(self):
        # One folder given twice stands in for two letter cases of a folder on a
        # case-insensitive disk, which realpath does not fold together.
        output = self.run_install(["panel"], [self.dest, self.dest])
        self.assertEqual(output.count("Linked "), 1)
        self.assertLine(output, "Already linked", self.dest / "panel")
        self.assertLinked(self.dest, ["panel"], install.SKILLS)
        # When a later folder stops the run, the error counts one link, not two: the second
        # spelling finds the link the first one made.
        (self.dest / "panel").unlink()
        other = self.home / "other/skills"
        with self.deny(Path.symlink_to, lambda link: link.parent == other), self.assertRaises(OSError) as caught:
            self.run_install(["panel"], [self.dest, self.dest, other])
        self.assertIn(
            f"Permission denied: '{other / 'panel'}'. Links made before this remain: 1 in {self.dest}.",
            str(caught.exception),
        )

    def test_failure_in_a_later_folder_keeps_earlier_links_and_resumes(self):
        other = self.home / "other/skills"
        with self.deny(Path.symlink_to, lambda link: link.parent == other):
            with self.assertRaisesRegex(OSError, re.escape(f"Links made before this remain: 3 in {self.dest}.")):
                self.run_install(["deliver"], [self.dest, other])
            code, output, errors = self.run_main("--into", str(other), "triage")
        self.assertEqual(code, 1)
        self.assertRegex(
            errors, rf"^Installation stopped\. .*Links made before this remain: 1 in {re.escape(str(self.dest))}\."
        )
        self.assertLine(output, "Linked", self.dest / "triage")
        self.assertLinked(self.dest, [*CHAINS["deliver"], "triage"], install.SKILLS)
        self.run_install(["deliver"], [self.dest, other])
        self.assertLinked(other, CHAINS["deliver"], install.SKILLS)
        # A folder that cannot be created stops the run the same way.
        third = self.home / "third/skills"
        with self.deny(Path.mkdir, lambda folder: folder == third), self.assertRaises(OSError) as caught:
            self.run_install(["retro"], [self.dest, other, third])
        self.assertIn(f"Links made before this remain: 1 in {self.dest}, 1 in {other}.", str(caught.exception))

    def test_failure_partway_through_a_folder_keeps_prerequisites(self):
        # backlog needs reconcile, which is linked first and stays usable.
        with (
            self.deny(Path.symlink_to, lambda link: link.name == "backlog"),
            self.assertRaisesRegex(OSError, re.escape(f"Links made before this remain: 1 in {self.dest}.")),
        ):
            self.run_install(["backlog"], [self.dest])
        self.assertLinked(self.dest, ["reconcile"], install.SKILLS)
        (self.dest / "reconcile").unlink()
        # With nothing linked, the error says so.
        with (
            self.deny(Path.symlink_to, lambda link: link.name == "reconcile"),
            self.assertRaisesRegex(OSError, "Permission denied.*No links were made") as caught,
        ):
            self.run_install(["backlog"], [self.dest])
        self.assertNotIn("remain", str(caught.exception))
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_closed_output_does_not_stop_the_install(self):
        # An agent may pipe the installer's output into a command that stops reading early.
        conflict = self.home / "conflict"
        (conflict / "panel").mkdir(parents=True)
        for unbuffered in (False, True):
            if self.dest.exists():
                shutil.rmtree(self.dest)
            read, write = os.pipe()
            os.close(read)
            with self.subTest(unbuffered=unbuffered), open(write, "w") as closed:
                result = self.run_with_streams(stdout=closed, unbuffered=unbuffered)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertLinked(self.dest, CHAINS)
                # A refusal still reaches standard error.
                refusal = self.run_with_streams("--into", str(conflict), "panel", stdout=closed, unbuffered=unbuffered)
                self.assertEqual(refusal.returncode, 1)
                self.assertIn("Installation stopped. Existing installation", refusal.stderr)

    def test_output_that_cannot_be_written_is_reported_once(self):
        # A stream opened only for reading fails every write, as a full disk does.
        conflict = self.home / "conflict"
        (conflict / "panel").mkdir(parents=True)
        for unbuffered in (False, True):
            if self.dest.exists():
                shutil.rmtree(self.dest)
            with self.subTest(unbuffered=unbuffered), open(os.devnull) as unwritable:
                result = self.run_with_streams("panel", stdout=unwritable, unbuffered=unbuffered)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr.count("Progress output stopped."), 1, result.stderr)
                self.assertIn("The run continues without it.", result.stderr)
                self.assertLinked(self.dest, ["panel"])
                refusal = self.run_with_streams(
                    "--into", str(conflict), "panel", stdout=unwritable, unbuffered=unbuffered
                )
                self.assertEqual(refusal.returncode, 1)
                self.assertIn("Installation stopped. Existing installation", refusal.stderr)
                # With nowhere to report anything, the install still finishes.
                result = self.run_with_streams(stdout=unwritable, stderr=unwritable, unbuffered=unbuffered)
                self.assertEqual(result.returncode, 0)
                self.assertLinked(self.dest, CHAINS)

    def test_folder_names_that_are_not_text_do_not_stop_the_run(self):
        # On Linux a folder name can be any bytes. Printing it must not stop the run partway.
        into = os.fsencode(str(self.home)) + b"/caf\xe9/skills"
        result = subprocess.run(
            [sys.executable, str(self.repo / "install.py"), "--dry-run", "--into", into, "panel"],
            capture_output=True,
            env=self.installer_env(PYTHONIOENCODING="utf-8:strict"),
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"/caf\\udce9/skills/panel", result.stdout)

    def test_refusal_follows_the_lines_before_it(self):
        # With both streams in one pipe, the error must not jump ahead of buffered output.
        (self.dest / "panel").mkdir(parents=True)
        result = self.run_with_streams("panel", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode, 1)
        self.assertLess(result.stdout.index("Skills folder"), result.stdout.index("Installation stopped"))

    def test_unknown_agent_writes_nothing(self):
        self.assertIn("invalid choice", self.cli("--agent", "unknown", "panel", ok=False))
        self.assertEqual({p.name for p in self.home.iterdir()}, {self.repo.name})

    def test_conflict_in_any_folder_blocks_every_folder(self):
        mine = self.claude_dest / "panel"
        mine.mkdir(parents=True)
        self.refused("deliver", message=f"Existing installation at:\n  {mine}\n")
        self.assertFalse(self.dest.exists())
        self.assertEqual(list(self.claude_dest.iterdir()), [mine])
        self.cli("triage")
        self.assertLinked(self.dest, ["triage"])
        self.assertEqual({p.name for p in self.claude_dest.iterdir()}, {"panel", "triage"})
        self.assertFalse(mine.is_symlink())
        self.assertEqual((self.claude_dest / "triage").resolve(), self.repo / "skills/triage")

    def test_every_conflict_is_listed_with_where_it_leads(self):
        # An agent folder that links to another clone's skills holds that clone's files.
        other = self.home / "other clone/skills"
        (other / "panel").mkdir(parents=True)
        self.claude_dest.parent.mkdir()
        self.claude_dest.symlink_to(other, target_is_directory=True)
        self.dest.mkdir(parents=True)
        (self.dest / "prune").symlink_to(self.home / "moved/skills/prune")
        output = self.cli("deliver", ok=False)
        self.assertIn(f"\n  {self.dest / 'prune'}, which links to {self.home / 'moved/skills/prune'}\n", output)
        self.assertIn(f"\n  {self.claude_dest / 'panel'}, which is {other / 'panel'}\n", output)
        self.assertIn(
            "If the skills folder itself links into another checkout, remove only that link, "
            "using rm without -r or a trailing slash.",
            output,
        )

    def test_blocked_agent_folder_blocks_every_folder(self):
        (self.home / ".claude").write_text("keep")
        self.refused("--agent", "claude", "panel", message="usable directory")
        self.assertFalse(self.dest.exists())
        self.assertEqual((self.home / ".claude").read_text(), "keep")

    def test_folders_that_share_a_location_are_linked_once(self):
        self.dest.mkdir(parents=True)
        self.claude_dest.parent.mkdir()
        self.claude_dest.symlink_to(self.dest, target_is_directory=True)
        output = self.cli("panel", "--into", str(self.dest), "--into", f"{self.claude_dest}/")
        self.assertEqual(output.count("Linked "), 1)
        self.assertLine(output, "Skills folder", f"{self.claude_dest} (same as {self.dest})")
        self.assertEqual(output.count("Skills folder"), 2)
        self.assertLinked(self.dest, ["panel"])

    def test_agent_folder_linked_to_a_missing_shared_folder(self):
        self.claude_dest.parent.mkdir()
        self.claude_dest.symlink_to(self.dest, target_is_directory=True)
        output = self.cli("panel")
        self.assertEqual(output.count("Linked "), 1)
        self.assertLinked(self.dest, ["panel"])

    def test_preview_covers_every_folder_without_writing(self):
        self.claude_dest.parent.mkdir()
        output = self.cli("--dry-run", "--agent", "antigravity", "panel")
        for folder in [self.dest, self.claude_dest, self.antigravity_dest]:
            self.assertLine(output, "Would link", folder / "panel")
        self.assertEqual(list(self.claude_dest.parent.iterdir()), [])
        self.assertFalse(self.dest.parent.exists())
        self.assertFalse((self.home / ".gemini").exists())

    def test_cycle_rejected(self):
        with patch.dict(install.REQUIRES, panel=("deliver",)), self.assertRaisesRegex(ValueError, "Circular"):
            self.run_install(["deps"], [self.dest])
        self.assertFalse(self.dest.exists())

    def test_docs_and_required_links_match_installer(self):
        self.assertEqual(set(install.REQUIRES), {p.parent.name for p in install.SKILLS.glob("*/SKILL.md")})
        self.assertEqual(set(install.REQUIRES), set(CHAINS))
        versions = set()
        for name, required in install.REQUIRES.items():
            path = install.SKILLS / name / "SKILL.md"
            text = path.read_text()
            # Any link into a sibling skill, inline or by reference, needs it as a prerequisite.
            links = re.findall(r"(?:\]\(|^\s*\[[^\]]+\]:\s*)\.\./([\w-]+)/", text, re.MULTILINE)
            self.assertEqual(set(links), set(required), name)
            versions.add(re.search(r'^  workflow-version: "([^"]+)"$', text, re.MULTILINE).group(1))
        self.assertEqual(len(versions), 1)
        # The README's skill table lists what each skill also installs.
        rows = dict(
            re.findall(
                r"^\| \[`([\w-]+)`\]\(skills/[\w-]+/SKILL\.md\) \| .* \| (.*) \|$",
                (ROOT / "README.md").read_text(),
                re.MULTILINE,
            )
        )
        self.assertEqual(set(rows), set(CHAINS))
        for name, also in rows.items():
            self.assertEqual(set(re.findall(r"`([\w-]+)`", also)), set(CHAINS[name]) - {name}, name)


if __name__ == "__main__":
    unittest.main()
