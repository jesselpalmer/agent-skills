"""Exercise the real installer under temporary homes, without touching user skills."""

import itertools
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import install


ROOT = Path(install.__file__).resolve().parent
CHAINS = {
    "start-task": ["start-task"],
    "panel": ["panel"],
    "prune": ["prune"],
    "ship": ["panel", "prune", "ship"],
    "coordinate": ["panel", "prune", "ship", "coordinate"],
    "deps": ["panel", "prune", "ship", "coordinate", "deps"],
    "triage": ["triage"],
    "reconcile": ["reconcile"],
    "backlog": ["reconcile", "backlog"],
    "coverage": ["triage", "panel", "prune", "ship", "coordinate", "ci", "wrap", "coverage"],
    "ci": ["panel", "prune", "ship", "coordinate", "ci"],
    "ready": ["ready"],
    "design": ["panel", "design"],
    "retro": ["retro"],
    "wrap": ["prune", "wrap"],
    "release": ["panel", "prune", "ship", "release"],
    "do-the-things": ["reconcile", "triage", "panel", "prune", "ship", "coordinate", "wrap",
                      "backlog", "design", "ci", "coverage", "do-the-things"],
}


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home / "checkout with spaces"
        self.dest = self.home / ".agents" / "skills"
        shutil.copytree(ROOT / "skills", self.repo / "skills")
        shutil.copy2(ROOT / "install.py", self.repo)

    def cli(self, *args, ok=True, cwd=None):
        result = subprocess.run(
            [sys.executable, str(self.repo / "install.py"), *args],
            env=dict(os.environ, HOME=str(self.home)), cwd=cwd or self.home,
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        if not ok:
            # Every refusal should be a handled message, not a traceback.
            self.assertNotIn("Traceback", result.stderr)
            self.assertRegex(result.stderr, r"(?m)^(Installation stopped\. |usage: )")
        return result.stdout + result.stderr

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
            ("ship", "coordinate", "wrap"), ("design", "ci", "release", "ready"),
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
        self.assertIn("Unknown skill", self.cli("panel", "../ship", ok=False))
        (self.repo / "skills/ship/SKILL.md").unlink()
        self.assertIn("ship/SKILL.md", self.cli("deps", ok=False))
        self.assertFalse(self.dest.parent.exists())

    def test_missing_shared_cleanup_blocks_dependents_but_not_standalone(self):
        (self.repo / "skills/prune/SKILL.md").unlink()
        for name in ("ship", "wrap", "coordinate", "deps", "ci", "coverage", "release", "do-the-things"):
            self.assertIn("prune/SKILL.md", self.cli(name, ok=False))
            self.assertFalse(self.dest.exists())
        self.cli("triage", "reconcile", "ready")
        self.assertEqual({p.name for p in self.dest.iterdir()}, {"triage", "reconcile", "ready"})

    def test_backlog_requires_matching_tracker_instructions(self):
        sibling = self.repo / "skills/reconcile/SKILL.md"
        heading = "Apply only authorized tracker changes"
        anchor = heading.lower().replace(" ", "-")
        self.assertIn(f"## {heading}\n", sibling.read_text())
        self.assertIn(f"](../reconcile/SKILL.md#{anchor})",
                      (self.repo / "skills/backlog/SKILL.md").read_text())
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

    def test_ship_preflights_physical_prune_helper(self):
        relative = Path("prune/scripts/delete_local.py")
        helper = self.repo / "skills" / relative
        outside = self.home / helper.name
        helper.rename(outside)

        def rejected(reason):
            for flags in ([], ["--dry-run"]):
                with self.subTest(reason=reason, flags=flags):
                    self.assertIn(str(relative), self.cli("ship", *flags, ok=False))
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
        self.assertIn("Would link", self.cli("ship", "--dry-run"))
        self.assertFalse(self.dest.parent.exists())
        self.cli("ship")
        self.assertEqual((self.dest / relative).resolve(strict=True), helper)
        helper.rename(outside)
        self.assertIn(str(relative), self.cli("ship", ok=False))
        self.cli("panel")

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
        for args in [[], ["--dry-run"]]:
            self.assertIn("Existing installation", self.cli(*args, ok=False))
        self.assertEqual(list(self.dest.iterdir()), [old])
        self.assertEqual((old / "SKILL.md").read_text(), "customized")
        self.assertEqual(list(old.iterdir()), [old / "SKILL.md"])

    def test_version_two_prune_blocks_delivery_before_linking(self):
        file = self.repo / "skills/prune/SKILL.md"
        file.write_text(re.sub(r'workflow-version: "[0-9]+"', 'workflow-version: "2"', file.read_text()))
        for flags in ([], ["--dry-run"]):
            self.assertIn("Incompatible", self.cli("ship", *flags, ok=False))
            self.assertFalse(self.dest.parent.exists())

    def test_incompatible_sibling_blocks_before_linking(self):
        file = self.repo / "skills/ship/SKILL.md"
        file.write_text(re.sub(r'workflow-version: "[0-9]+"', 'workflow-version: "999999"', file.read_text()))
        self.assertIn("Incompatible", self.cli("deps", ok=False))
        self.assertFalse(self.dest.parent.exists())

    def test_upgrade_from_single_link_and_physical_sibling_resolution(self):
        self.dest.mkdir(parents=True)
        entry = self.dest / "coordinate"
        entry.symlink_to(self.repo / "skills/coordinate")
        self.cli("coordinate")
        self.assertTrue((self.dest / "ship").is_symlink())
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
            for link in re.findall(r'\]\((\.\./[\w-]+/SKILL\.md)(?:#[\w-]+)?\)', current.read_text()):
                pending.append((current.parent / link).resolve(strict=True))
        self.assertEqual(visited, {self.repo / "skills" / name / "SKILL.md"
                                   for name in CHAINS["coordinate"]})

    def test_dangling_foreign_and_equivalent_links(self):
        self.dest.mkdir(parents=True)
        link = self.dest / "panel"
        for target in [self.home / "missing", ROOT / "skills/panel"]:
            link.symlink_to(target)
            self.cli("ship", ok=False)
            self.assertEqual(os.readlink(link), str(target))
            link.unlink()
        relative = os.path.relpath(self.repo / "skills/panel", self.dest)
        link.symlink_to(relative)
        self.assertIn("Already linked", self.cli("ship"))
        self.assertEqual(os.readlink(link), relative)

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
                    for args in [["--dry-run"], []]:
                        self.assertIn("usable directory", self.cli("ship", *args, ok=False))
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
        existing = self.dest / "ship"
        existing.symlink_to(alternate / "skills/ship")
        self.assertIn("Already linked", self.cli("ship"))
        self.assertEqual(os.readlink(existing), str(alternate / "skills/ship"))
        self.assertTrue((self.dest / "panel").samefile(self.repo / "skills/panel"))

    def test_late_conflict_cannot_overwrite_or_nest(self):
        original = Path.symlink_to

        def race(link, target, **kwargs):
            link.mkdir()
            return original(link, target, **kwargs)

        with patch.object(Path, "symlink_to", race), self.assertRaises(FileExistsError):
            install.install(["panel"], [self.dest])
        self.assertEqual(list((self.dest / "panel").iterdir()), [])

    def assertLinked(self, folder, names, skills=None):
        skills = skills or self.repo / "skills"
        self.assertEqual({p.name for p in folder.iterdir()}, set(names))
        for name in names:
            self.assertTrue((folder / name).is_symlink())
            self.assertEqual((folder / name).resolve(), skills / name)

    def test_detected_agents_get_their_own_folders(self):
        (self.home / ".claude").mkdir()
        (self.home / ".gemini" / "config").mkdir(parents=True)
        output = self.cli("ship")
        for folder in [self.dest, self.home / ".claude/skills", self.home / ".gemini/config/skills"]:
            self.assertIn(f"Skills folder   {folder}", output)
            self.assertLinked(folder, CHAINS["ship"])
        self.assertIn("Already linked", self.cli("ship"))

    def test_legacy_antigravity_folder_is_detected(self):
        (self.home / ".gemini" / "antigravity").mkdir(parents=True)
        self.cli("panel")
        self.assertLinked(self.home / ".gemini/config/skills", ["panel"])

    def test_undetected_agents_are_skipped_unless_requested(self):
        (self.home / ".gemini").mkdir()
        self.cli("panel")
        self.assertLinked(self.dest, ["panel"])
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".gemini/config").exists())
        self.cli("panel", "--agent", "claude")
        self.assertLinked(self.home / ".claude/skills", ["panel"])
        self.assertFalse((self.home / ".gemini/config").exists())
        self.cli("--agent", "all", "panel")
        self.assertLinked(self.home / ".gemini/config/skills", ["panel"])

    def test_extra_folders_for_other_agents(self):
        work = self.home / "work"
        work.mkdir()
        self.cli("panel", "--into", "~/other agent/skills", "--into", "relative/skills", cwd=work)
        self.assertLinked(self.home / "other agent/skills", ["panel"])
        self.assertLinked(work / "relative/skills", ["panel"])
        self.assertFalse((self.home / "relative").exists())
        self.assertLinked(self.dest, ["panel"])

    def test_every_agent_and_extra_folder_on_a_fresh_home(self):
        self.cli("--agent", "all", "--into", "~/x/skills", "panel")
        for folder in [self.dest, self.home / ".claude/skills", self.home / ".gemini/config/skills",
                       self.home / "x/skills"]:
            self.assertLinked(folder, ["panel"])

    def test_invalid_extra_folders_write_nothing(self):
        values = ["", "  ", "~no-such-user-for-agent-skills/skills", str(self.repo),
                  str(self.repo / "skills/panel/extra"), "~/.agents/skills/panel/extra", "/"]
        for value in values:
            with self.subTest(value=value):
                for flags in ([], ["--dry-run"]):
                    self.cli("--into", value, "panel", *flags, ok=False)
                    self.assertEqual({p.name for p in self.home.iterdir()}, {self.repo.name})
                    self.assertEqual(sorted(p.name for p in (self.repo / "skills/panel").iterdir()),
                                     ["SKILL.md", "agents"])

    def test_agent_folder_linked_to_this_checkout_counts_as_installed(self):
        (self.home / ".claude").mkdir()
        (self.home / ".claude/skills").symlink_to(self.repo / "skills", target_is_directory=True)
        output = self.cli("panel")
        self.assertIn(f"Already linked  {self.home / '.claude/skills/panel'}", output)
        self.assertLinked(self.dest, ["panel"])
        self.assertTrue((self.repo / "skills/panel/SKILL.md").is_file())

    def test_detected_folders_can_be_skipped(self):
        (self.home / ".claude").mkdir()
        mine = self.home / ".claude/skills/ship"
        mine.mkdir(parents=True)
        output = self.cli("ship", ok=False)
        self.assertIn("Claude Code detected; skip with --no-detect", output)
        self.assertFalse(self.dest.exists())
        self.cli("--no-detect", "ship")
        self.assertLinked(self.dest, CHAINS["ship"])
        self.assertEqual(list(mine.parent.iterdir()), [mine])
        self.assertIn("Existing installation", self.cli("--no-detect", "--agent", "claude", "ship", ok=False))

    def test_settings_file_is_not_an_agent(self):
        (self.home / ".claude").write_text("not a folder")
        self.cli("panel")
        self.assertLinked(self.dest, ["panel"])
        self.assertEqual((self.home / ".claude").read_text(), "not a folder")

    def test_unreadable_settings_folder_is_not_detected(self):
        if os.geteuid() == 0:
            self.skipTest("Permissions do not apply to root")
        gemini = self.home / ".gemini"
        (gemini / "config").mkdir(parents=True)
        gemini.chmod(0)
        self.addCleanup(gemini.chmod, 0o700)
        self.cli("panel")
        self.assertLinked(self.dest, ["panel"])

    def test_unwritable_agent_folder_writes_nothing(self):
        if os.geteuid() == 0:
            self.skipTest("Permissions do not apply to root")
        claude = self.home / ".claude"
        claude.mkdir()
        claude.chmod(0o555)
        self.addCleanup(claude.chmod, 0o755)
        for flags in ([], ["--dry-run"]):
            self.assertIn("is not writable", self.cli("panel", *flags, ok=False))
            self.assertFalse(self.dest.parent.exists())
        self.assertEqual(list(claude.iterdir()), [])

    def test_alias_missed_by_realpath_is_linked_once(self):
        # A different letter case on a case-insensitive disk reaches install() as two folders.
        install.install(["panel"], [self.dest, self.dest])
        self.assertLinked(self.dest, ["panel"], install.SKILLS)

    def test_failure_in_a_later_folder_keeps_earlier_links_and_resumes(self):
        other = self.home / "other/skills"
        original = Path.symlink_to

        def refuse_other(link, target, **kwargs):
            if link.parent == other:
                raise PermissionError(13, "Permission denied", str(link))
            return original(link, target, **kwargs)

        with patch.object(Path, "symlink_to", refuse_other):
            with self.assertRaisesRegex(OSError, "links listed above remain"):
                install.install(["ship"], [self.dest, other])
        self.assertLinked(self.dest, CHAINS["ship"], install.SKILLS)
        install.install(["ship"], [self.dest, other])
        self.assertLinked(other, CHAINS["ship"], install.SKILLS)

    def test_unknown_agent_writes_nothing(self):
        self.assertIn("invalid choice", self.cli("--agent", "unknown", "panel", ok=False))
        self.assertEqual({p.name for p in self.home.iterdir()}, {self.repo.name})

    def test_conflict_in_any_folder_blocks_every_folder(self):
        (self.home / ".claude").mkdir()
        mine = self.home / ".claude/skills/panel"
        mine.mkdir(parents=True)
        for flags in ([], ["--dry-run"]):
            self.assertIn("Existing installation", self.cli("ship", *flags, ok=False))
            self.assertFalse(self.dest.exists())
            self.assertEqual(list(mine.parent.iterdir()), [mine])
        self.cli("triage")
        self.assertLinked(self.dest, ["triage"])
        self.assertEqual({p.name for p in mine.parent.iterdir()}, {"panel", "triage"})
        self.assertFalse(mine.is_symlink())
        self.assertEqual((mine.parent / "triage").resolve(), self.repo / "skills/triage")

    def test_blocked_agent_folder_blocks_every_folder(self):
        (self.home / ".claude").write_text("keep")
        for flags in ([], ["--dry-run"]):
            self.assertIn("usable directory", self.cli("--agent", "claude", "panel", *flags, ok=False))
            self.assertFalse(self.dest.exists())
        self.assertEqual((self.home / ".claude").read_text(), "keep")

    def test_folders_that_share_a_location_are_linked_once(self):
        self.dest.mkdir(parents=True)
        (self.home / ".claude").mkdir()
        (self.home / ".claude/skills").symlink_to(self.dest, target_is_directory=True)
        output = self.cli("panel", "--into", str(self.dest))
        self.assertEqual(output.count("Linked "), 1)
        self.assertIn(f"Skills folder   {self.home / '.claude/skills'} (same as {self.dest})", output)
        self.assertEqual(output.count("Skills folder"), 2)
        self.assertLinked(self.dest, ["panel"])

    def test_agent_folder_linked_to_a_missing_shared_folder(self):
        (self.home / ".claude").mkdir()
        (self.home / ".claude/skills").symlink_to(self.dest, target_is_directory=True)
        output = self.cli("panel")
        self.assertEqual(output.count("Linked "), 1)
        self.assertLinked(self.dest, ["panel"])

    def test_preview_covers_every_folder_without_writing(self):
        (self.home / ".claude").mkdir()
        output = self.cli("--dry-run", "--agent", "antigravity", "panel")
        for folder in [self.dest, self.home / ".claude/skills", self.home / ".gemini/config/skills"]:
            self.assertIn(f"Would link      {folder / 'panel'}", output)
        self.assertEqual(list((self.home / ".claude").iterdir()), [])
        self.assertFalse(self.dest.parent.exists())
        self.assertFalse((self.home / ".gemini").exists())

    def test_cycle_rejected(self):
        with patch.dict(install.REQUIRES, panel=("ship",)):
            with self.assertRaisesRegex(ValueError, "Circular"):
                install.install(["deps"], [self.dest])
        self.assertFalse(self.dest.exists())

    def test_docs_and_required_links_match_installer(self):
        self.assertEqual(set(install.REQUIRES), {p.parent.name for p in install.SKILLS.glob("*/SKILL.md")})
        self.assertEqual(set(install.REQUIRES), set(CHAINS))
        versions = set()
        for name, required in install.REQUIRES.items():
            path = install.SKILLS / name / "SKILL.md"
            text = path.read_text()
            links = re.findall(r"\]\(\.\./([\w-]+)/SKILL\.md(?:#[\w-]+)?\)", text)
            self.assertEqual(set(links), set(required), name)
            versions.add(re.search(r'^  workflow-version: "([^"]+)"$', text, re.M).group(1))
            self.assertIn(f"(skills/{name}/SKILL.md)", (ROOT / "README.md").read_text())
        self.assertEqual(len(versions), 1)


if __name__ == "__main__":
    unittest.main()
