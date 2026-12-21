"""Check CHANGELOG.md's format, the script that copies a section into a GitHub Release, and the issue forms."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import changelog_section

SAMPLE = """# Changelog

Intro.

## [0.2.0] - 2027-02-10

### Fixed
- **triage:** no longer loads for "pick a lunch spot". (#55)

## [0.1.0] - 2027-01-15

First release.

[0.2.0]: https://github.com/jesselpalmer/codepail/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/jesselpalmer/codepail/releases/tag/v0.1.0
"""


class SectionTests(unittest.TestCase):
    def test_returns_the_newest_section_body(self):
        self.assertEqual(
            changelog_section.section(SAMPLE, "0.2.0"),
            '### Fixed\n- **triage:** no longer loads for "pick a lunch spot". (#55)\n',
        )

    def test_drops_link_references_from_the_last_section(self):
        only = SAMPLE.replace(SAMPLE[SAMPLE.index("## [0.2.0]") : SAMPLE.index("## [0.1.0]")], "")
        self.assertEqual(changelog_section.section(only, "0.1.0"), "First release.\n")

    def test_refuses_a_version_that_is_not_the_newest(self):
        with self.assertRaisesRegex(ValueError, "newest section .* is 0.2.0, not 0.1.0"):
            changelog_section.section(SAMPLE, "0.1.0")

    def test_refuses_a_file_without_sections(self):
        with self.assertRaisesRegex(ValueError, "no version sections"):
            changelog_section.section("# Changelog\n\nNothing yet.\n", "0.1.0")

    def test_refuses_an_unreleased_or_undated_first_section(self):
        for heading in ("## [Unreleased]", "## [0.1.0]", "## 0.1.0 - 2027-01-15"):
            with self.subTest(heading=heading), self.assertRaisesRegex(ValueError, "should look like"):
                changelog_section.section(f"# Changelog\n\n{heading}\n\nText.\n", "0.1.0")

    def test_refuses_an_empty_section(self):
        with self.assertRaisesRegex(ValueError, "is empty"):
            changelog_section.section("## [0.1.0] - 2027-01-15\n\n## [0.0.9] - 2027-01-01\n\nOld.\n", "0.1.0")

    def test_refuses_a_bad_version(self):
        for version in ("v0.1.0", "0.1", "latest"):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "is not a version"):
                changelog_section.section(SAMPLE, version)

    def test_main_reports_errors_without_a_traceback(self):
        self.assertEqual(changelog_section.main(["0.1.0", "--file", str(ROOT / "no-such-file.md")]), 1)


class ChangelogFileTests(unittest.TestCase):
    def test_every_section_heading_is_a_dated_version(self):
        # No [Unreleased] section: the release skill drafts each section when a release is prepared.
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        headings = [line for line in text.splitlines() if line.startswith("## ")]
        for heading in headings:
            with self.subTest(heading=heading):
                self.assertRegex(heading, changelog_section.HEADING)


class IssueFormTests(unittest.TestCase):
    def test_forms_list_every_agent_in_the_readme_table(self):
        # Each row of the README's compatibility table starts with the agent's name, then maybe a version.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        section = readme.split("\n## Compatibility\n", 1)[1].split("\n## ", 1)[0]
        rows = [
            line for line in section.splitlines() if line.startswith("| ") and not line.startswith(("| Agent", "| ---"))
        ]
        agents = [re.sub(r" \d[\w.]*$", "", row.split("|")[1].strip()) for row in rows]
        self.assertGreater(len(agents), 3)
        for form in ("1-bug.yml", "2-skill-misfire.yml", "3-agent-compatibility.yml"):
            text = (ROOT / ".github/ISSUE_TEMPLATE" / form).read_text(encoding="utf-8")
            options = re.search(r"id: agent\n.*?options: \[(.+?)\]", text, re.DOTALL).group(1)
            for agent in agents:
                with self.subTest(form=form, agent=agent):
                    self.assertIn(agent, [option.strip() for option in options.split(",")])


if __name__ == "__main__":
    unittest.main()
