"""Check every skill against the Agent Skills specification so that any agent can load it.

The rules follow https://agentskills.io/specification. Parsing stays deliberately
strict: plain one-line values and one nested map are the forms every agent's
frontmatter reader handles.
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
SKILL_FILES = sorted((ROOT / "skills").glob("*/SKILL.md"))
SKILL_NAMES = [path.parent.name for path in SKILL_FILES]
FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# Codex mentions skills as $name. Other agents use /name or no prefix, so the
# instructions name skills without one. Shell variables such as $prune_dir differ.
SIGIL = re.compile(r"\$(" + "|".join(map(re.escape, SKILL_NAMES)) + r")(?![\w-])")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def split(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise AssertionError(f"{path} must open with frontmatter on its first line")
    header, separator, body = text[4:].partition("\n---\n")
    if not separator:
        raise AssertionError(f"{path} has unterminated frontmatter")
    return header, body


def scalar(value, where):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        if value[0] in inner or "\\" in inner:
            raise AssertionError(f"{where}: avoid escapes in quoted values")
        return inner
    # Plain YAML scalars cannot hold these, and some agents parse frontmatter loosely.
    if not value or value[0] in "!&*[]{}|>%@`#,?:-\"'" or ": " in value or " #" in value:
        raise AssertionError(f"{where}: quote this value or simplify it: {value!r}")
    return value


def frontmatter(path):
    header, _ = split(path)
    fields = {}
    current = None
    for number, line in enumerate(header.split("\n"), start=2):
        where = f"{path.relative_to(ROOT)}:{number}"
        nested = re.fullmatch(r"  ([a-z0-9][a-z0-9-]*): (.+)", line)
        top = re.fullmatch(r"([a-z][a-z-]*):(?: (.+))?", line)
        if nested and isinstance(current, dict):
            current[nested.group(1)] = scalar(nested.group(2), where)
        elif top and top.group(1) not in fields:
            current = {} if top.group(2) is None else scalar(top.group(2), where)
            fields[top.group(1)] = current
        else:
            raise AssertionError(f"{where}: unsupported frontmatter line {line!r}")
    return fields


def anchors(path):
    headings = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


class SkillSpecTests(unittest.TestCase):
    def test_skills_exist(self):
        self.assertGreater(len(SKILL_FILES), 0)

    def test_frontmatter_follows_the_specification(self):
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                fields = frontmatter(path)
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
                metadata = fields.get("metadata", {})
                self.assertIsInstance(metadata, dict, "metadata must be a map of strings")

    def test_frontmatter_matches_a_yaml_parser(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                self.assertEqual(yaml.safe_load(split(path)[0]), frontmatter(path))

    def test_instructions_stay_within_recommended_size(self):
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                self.assertLess(split(path)[1].count("\n"), 500)

    def test_instructions_work_in_any_agent(self):
        for path in SKILL_FILES:
            with self.subTest(skill=path.parent.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(SIGIL.findall(text), [], "Name skills without Codex's $ prefix")
                # Claude Code runs !`command` while loading a skill, before anyone reviews it.
                self.assertNotIn("!`", text)

    def test_relative_links_resolve(self):
        for path in [ROOT / "README.md", *SKILL_FILES]:
            for target in LINK.findall(path.read_text(encoding="utf-8")):
                if re.match(r"[a-z][a-z0-9+.-]*:", target):
                    continue
                with self.subTest(file=str(path.relative_to(ROOT)), link=target):
                    file, _, fragment = target.partition("#")
                    linked = (path.parent / file).resolve() if file else path
                    self.assertTrue(linked.exists(), f"Missing {linked}")
                    if fragment and linked.suffix == ".md":
                        self.assertIn(fragment, anchors(linked))


if __name__ == "__main__":
    unittest.main()
