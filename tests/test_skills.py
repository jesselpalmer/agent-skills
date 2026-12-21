"""Check every skill against the Agent Skills specification so that any agent can load it.

The rules follow https://agentskills.io/specification. Parsing stays deliberately
strict: it accepts only one-line values and maps nested one level deep, forms that
even simple frontmatter readers handle. Plain values that YAML would read as
something other than text, such as `yes`, `1.0` or a date, must be quoted, so this
parser reads the same text as YAML even where PyYAML is not installed to confirm it.
"""

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_FILES = sorted((ROOT / "skills").glob("*/SKILL.md"))
SKILL_NAMES = [path.parent.name for path in SKILL_FILES]
FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# Codex mentions skills as $name. Other agents use /name or no prefix, so the
# instructions name skills without one. Shell variables such as $prune_dir differ.
SIGIL = re.compile(r"\$(" + "|".join(map(re.escape, SKILL_NAMES)) + r")(?![\w-])")
# Plain values that YAML 1.1 or 1.2 reads as null, a boolean, a number, a date, a
# merge key (<<), or the YAML 1.1 value key (=). Numbers include binary, octal,
# hexadecimal and base 60, such as 1:30.
NOT_TEXT = re.compile(
    r"(?i:~|null|true|false|yes|no|y|n|on|off)"
    r"|[-+]?(0b[01_]+|0o?[0-7_]+|0x[\da-fA-F_]+)"
    r"|[-+]?(\d[\d_]*(:[0-5]?\d)*(\.[\d_]*)?|\.\d[\d_]*)([eE][-+]?\d+)?"
    r"|[-+]?\.(?i:inf|nan)"
    r"|\d{4}-\d\d?-\d\d?([Tt ].*)?"
    r"|<<|="
)
LINK = re.compile(
    r'\]\(([^)\s]+)(?:\s+"[^"]*")?\)|^\s*\[[^\]]+\]:\s*(\S+)|\b(?:src|srcset|href)="([^"\s]+)', re.MULTILINE
)
FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)


def frontmatter_text(text, where):
    if not text.startswith("---\n"):
        raise AssertionError(f"{where} must open with frontmatter on its first line")
    header, separator, _ = text[4:].partition("\n---\n")
    if not separator:
        raise AssertionError(f"{where} has unterminated frontmatter")
    return header


def scalar(value, where):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        if value[0] in inner or "\\" in inner:
            raise AssertionError(f"{where}: avoid escapes in quoted values")
        return inner
    # Plain YAML values cannot start with most of these, and some agents parse frontmatter
    # loosely, so require quotes for all of them. YAML also drops spaces around a plain value,
    # and some readers reject tabs.
    if (
        not value
        or value[0] in "!&*[]{}|>%@`#,?:-\"'"
        or value.endswith(":")
        or ": " in value
        or " #" in value
        or value != value.strip()
        or "\t" in value
    ):
        raise AssertionError(f"{where}: quote this value or simplify it: {value!r}")
    if NOT_TEXT.fullmatch(value):
        raise AssertionError(f"{where}: YAML reads {value!r} as something other than text. Quote it.")
    return value


def frontmatter(text, where):
    header = frontmatter_text(text, where)
    fields = {}
    current = None
    for number, line in enumerate(header.split("\n"), start=2):
        at = f"{where}:{number}"
        nested = re.fullmatch(r"  ([a-z0-9][a-z0-9-]*): (.+)", line)
        top = re.fullmatch(r"([a-z][a-z-]*):(?: (.+))?", line)
        if nested and isinstance(current, dict):
            key, value = nested.groups()
            if key in current:
                raise AssertionError(f"{at}: duplicate key {key!r}")
            current[key] = scalar(value, at)
        elif top:
            key, value = top.groups()
            if key in fields:
                raise AssertionError(f"{at}: duplicate key {key!r}")
            current = {} if value is None else scalar(value, at)
            fields[key] = current
        else:
            raise AssertionError(f"{at}: unsupported frontmatter line {line!r}")
    for key, value in fields.items():
        if value == {}:
            raise AssertionError(f"{where}: {key!r} has no entries. Remove it or add some.")
    return fields


def without_code(text):
    return FENCE.sub("", text)


def heading_slugs(text):
    headings = re.findall(r"^#+ (.+)$", without_code(text), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


def link_targets(text):
    # Markdown inline and reference links, and the src, srcset or href of an HTML element.
    return [inline or reference or html for inline, reference, html in LINK.findall(without_code(text))]


def anchors(path):
    return heading_slugs(path.read_text(encoding="utf-8"))


def local_links(path):
    """Return the link targets in a Markdown file, leaving out URLs."""
    targets = link_targets(path.read_text(encoding="utf-8"))
    return [target for target in targets if not re.match(r"[a-z][a-z0-9+.-]*:", target)]


class ParserTests(unittest.TestCase):
    def test_plain_values_must_read_as_text(self):
        for value in (
            "Use it for:",
            "1.0",
            "1.",
            "3",
            "017",
            "1e3",
            "0x1F",
            "+0x1F",
            "0b101",
            "1:30",
            "12:30",
            ".inf",
            "-.inf",
            ".NaN",
            "yes",
            "Off",
            "null",
            "~",
            "2026-12-14",
            "<<",
            "=",
            "key: value",
            "text # comment",
            "- item",
            "[list]",
            " lead",
            "trail ",
            "a\tb",
        ):
            with self.subTest(value=value), self.assertRaises(AssertionError):
                scalar(value, "fixture")
        for value in ("Plan a release. Use for tags", "v1.0", "1.0.2", "Version 2", ".", '"3"', "'yes'"):
            with self.subTest(value=value):
                self.assertEqual(scalar(value, "fixture"), value.strip("\"'"))

    def test_frontmatter_rejects_duplicates_and_empty_maps(self):
        cases = {
            "name: a\nname: b": "duplicate key 'name'",
            'metadata:\n  v: "1"\n  v: "2"': "duplicate key 'v'",
            "metadata:": "has no entries",
            "name: a\n  stray: value": "unsupported frontmatter line",
        }
        for header, message in cases.items():
            with self.subTest(header=header), self.assertRaisesRegex(AssertionError, message):
                frontmatter(f"---\n{header}\n---\nBody\n", "fixture")
        self.assertEqual(
            frontmatter('---\nname: a\nmetadata:\n  v: "1"\n---\n', "fixture"), {"name": "a", "metadata": {"v": "1"}}
        )

    def test_skill_prefix_detection(self):
        self.assertEqual(SIGIL.findall("Use $panel, then $do-the-things."), ["panel", "do-the-things"])
        self.assertEqual(SIGIL.findall("Set $prune_dir and $deliver-it, or run panel."), [])

    def test_link_and_anchor_extraction(self):
        backlog = ROOT / "skills/backlog/SKILL.md"
        self.assertIn("../reconcile/SKILL.md#apply-only-authorized-tracker-changes", local_links(backlog))
        self.assertIn("apply-only-authorized-tracker-changes", anchors(ROOT / "skills/reconcile/SKILL.md"))
        text = '# Real heading\n[a](one.md "Title")\n[b]: two.md\n```text\n# Not a heading\n[c](three.md)\n```\n'
        self.assertEqual(link_targets(text), ["one.md", "two.md"])
        self.assertEqual(heading_slugs(text), {"real-heading"})


class SkillSpecTests(unittest.TestCase):
    def test_skills_exist(self):
        self.assertGreater(len(SKILL_FILES), 0)

    def test_frontmatter_follows_the_specification(self):
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                fields = frontmatter(path.read_text(encoding="utf-8"), path.relative_to(ROOT))
                self.assertLessEqual(set(fields), FIELDS, "Unknown fields are not portable")
                name = fields.get("name")
                self.assertEqual(name, path.parent.name, "name must match the folder")
                self.assertLessEqual(len(name), 64)
                self.assertTrue(NAME.fullmatch(name), "Use lowercase letters, digits, and single hyphens")
                description = fields.get("description")
                self.assertIsInstance(description, str)
                self.assertTrue(1 <= len(description) <= 1024, "description must be 1 to 1024 characters")
                if "compatibility" in fields:
                    self.assertIsInstance(fields["compatibility"], str)
                    self.assertTrue(1 <= len(fields["compatibility"]) <= 500)
                for field in ("license", "allowed-tools"):
                    if field in fields:
                        self.assertIsInstance(fields[field], str)
                # scalar() has already required every metadata value to read as text.
                self.assertIsInstance(fields.get("metadata", {}), dict, "metadata must be a map")

    def test_every_skill_states_the_repository_license(self):
        # A skill is often copied or uploaded on its own, away from the LICENSE file, so each
        # one names the license in the specification's optional license field. If LICENSE
        # changes, this fails until every skill names the new license.
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License"))
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                fields = frontmatter(path.read_text(encoding="utf-8"), path.relative_to(ROOT))
                self.assertEqual(fields.get("license"), "MIT")

    def test_frontmatter_meets_claude_upload_rules(self):
        # Claude adds these rules to the specification's: a skill's name must not contain
        # the reserved words "anthropic" or "claude", and neither its name nor its description
        # may contain XML tags. Anthropic's own validator (skill-creator's quick_validate.py)
        # rejects any angle bracket in a description, so this check does too.
        # https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                fields = frontmatter(path.read_text(encoding="utf-8"), path.relative_to(ROOT))
                for word in ("anthropic", "claude"):
                    self.assertNotIn(word, fields["name"], f"{word!r} is reserved in skill names")
                for field in ("name", "description"):
                    self.assertFalse(set("<>") & set(fields[field]), f"{field} must not contain < or >")

    def test_frontmatter_matches_a_yaml_parser(self):
        try:
            import yaml
        except ImportError:
            # CI sets REQUIRE_PYYAML so that this check can't quietly stop running there.
            if os.environ.get("REQUIRE_PYYAML"):
                raise
            self.skipTest("PyYAML is not installed")
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(yaml.safe_load(frontmatter_text(text, path)), frontmatter(text, path))

    def test_skill_file_stays_within_recommended_size(self):
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                # The specification asks for SKILL.md under 500 lines. Its guidance of
                # under 5000 tokens for the body is not measured here.
                self.assertLess(path.read_text(encoding="utf-8").count("\n"), 500)

    def test_instructions_work_in_any_agent(self):
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(SIGIL.findall(text), [], "Name skills without Codex's $ prefix")
                for line in text.splitlines():
                    if re.search(r"(?i)\bcodex\b", line):
                        self.assertIn("fork_turns", line, "Name Codex only in agent-specific examples")
                # Claude Code runs !`command` as it loads a skill, without a prompt and before
                # the model sees the text, and stops the skill if the command is not allowed.
                self.assertNotIn("!`", text)
                # Claude Code also replaces $ARGUMENTS, $0, $1 and so on with the arguments a
                # skill was given, and ${CLAUDE_SKILL_DIR} and similar variables with its own
                # values, so the same text would read differently there.
                self.assertNotRegex(text, r"\$(ARGUMENTS\b|\d|\{CLAUDE_)")

    def test_codex_prompt_names_its_own_skill(self):
        # Codex reads agents/openai.yaml for a display name and default prompt. The prompt must
        # invoke this skill as Codex does, with $ and the skill's own name. Other agents ignore
        # the file.
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                text = (path.parent / "agents/openai.yaml").read_text(encoding="utf-8")
                name = re.escape(path.parent.name)
                self.assertRegex(text, rf'(?m)^  default_prompt: "[^"]*\${name}(?![\w-])[^"]*"$')

    def test_readme_badge_counts_every_skill(self):
        # The skills badge is a fixed image, so nothing else updates it when a skill is added or removed.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        # Count badge URLs on their own as well, so a copy with other alt text can't go unchecked.
        badges = re.findall(r'img\.shields\.io/badge/skills-(\d+)-[^"]*" alt="(\d+) skills"', readme)
        self.assertTrue(badges, 'README has no skills badge written as <img src="..." alt="N skills">')
        self.assertEqual(len(badges), len(re.findall(r"img\.shields\.io/badge/skills-", readme, re.IGNORECASE)))
        for count, alt in badges:
            self.assertEqual((int(count), int(alt)), (len(SKILL_FILES), len(SKILL_FILES)))

    def test_relative_links_resolve(self):
        for path in [
            ROOT / "README.md",
            ROOT / "CONTRIBUTING.md",
            ROOT / "AGENTS.md",
            ROOT / "brand/README.md",
            *SKILL_FILES,
            *sorted((ROOT / "tests").glob("*.md")),
        ]:
            for target in local_links(path):
                with self.subTest(file=str(path.relative_to(ROOT)), link=target):
                    file, _, fragment = target.partition("#")
                    linked = (path.parent / file).resolve() if file else path
                    self.assertTrue(linked.exists(), f"Missing {linked}")
                    if fragment and linked.suffix == ".md":
                        self.assertIn(fragment, anchors(linked))

    def test_skill_links_stay_inside_the_skills_folder(self):
        # Agents may resolve a link from the installed folder, which sits beside the other
        # skills but not beside the rest of this checkout.
        for path in SKILL_FILES:
            for target in local_links(path):
                with self.subTest(skill=path.parent.name, link=target):
                    inside = os.path.normpath(os.path.join(path.parent.name, target.partition("#")[0]))
                    self.assertFalse(inside.startswith(".."), "Link only to files in skills/")


if __name__ == "__main__":
    unittest.main()
