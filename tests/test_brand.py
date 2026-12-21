"""Check the brand's color values and role names in the three files that state them.

Nothing in the repository generates one brand file from another. brand/tokens.css and
brand/tokens.json each state every color, tokens.json maps each role to a light and a dark color
by name, and brand/README.md repeats the roles and some of the hex values for people. These tests
catch a color that differs between the two token files, a role that differs between tokens.json
and the README, a hex value in the README that is not its token's, a role that names a color
nobody defined, and a color change that breaks the contrast the README requires. They do not read
the uses, the comments or the contrast figures the files state in prose.
"""

import itertools
import json
import re
import unittest
from pathlib import Path

BRAND = Path(__file__).resolve().parents[1] / "brand"
HEX = re.compile(r"#[0-9A-F]{6}")
# A custom property in tokens.css whose value is a hex color, such as "--oxide-300: #E59B8A;".
CSS_COLOR = re.compile(r"^\s*--([a-z0-9-]+):\s*(#\w*)\s*;", re.MULTILINE)
# The README's role table: its header, the | --- | row, then every line up to the next blank one.
ROLE_TABLE = re.compile(r"^\| *Role *\| *For *\| *Light *\| *Dark *\|[ \t]*\n.*\n((?:.+\n?)+)", re.MULTILINE)
# A row of that table: | `role` | what it is for | `light` | `dark` |
ROLE_ROW = re.compile(r"\| *`([a-z0-9-]+)` *\|[^|]+\| *`([a-z0-9-]+)` *\| *`([a-z0-9-]+)` *\|")
# A row of the README's color table that gives one color: | `token` | `#RRGGBB` | use | contrast |
COLOR_ROW = re.compile(r"^\| *`([a-z0-9-]+)` *\| *`(#\w+)` *\|", re.MULTILINE)
# brand/README.md: "Text in `ink`, `ink-2`, `ink-3` and `accent` must be at least 4.5:1 on `bg`
# and on `surface` in both themes, and `on-band` must be at least 4.5:1 on `band`."
TEXT_PAIRS = (*itertools.product(("ink", "ink-2", "ink-3", "accent"), ("bg", "surface")), ("on-band", "band"))
THEMES = ("light", "dark")


def unique(pairs):
    """Build a dict from pairs. json.loads and dict() keep the last of two equal keys without a word."""
    found = {}
    for key, value in pairs:
        if key in found:
            raise AssertionError(f"duplicate key {key!r}")
        found[key] = value
    return found


def json_colors(tokens):
    """Name each color as tokens.css and the roles do: oxide-ramp's 300 is oxide-300, gray's 1 is gray-1."""
    colors = []
    for name, entry in tokens["color"].items():
        if "value" in entry:
            colors.append((name, entry["value"].upper()))
        else:
            group = name.removesuffix("-ramp")
            colors.extend((f"{group}-{step}", value.upper()) for step, value in entry.items())
    return unique(colors)


def css_colors(text):
    return unique((name, value.upper()) for name, value in CSS_COLOR.findall(text))


def readme_roles(readme):
    """Read every row of the README's role table. A row that is not written like the others is refused, not skipped."""
    table = ROLE_TABLE.search(readme)
    if not table:
        raise AssertionError("The README has no table headed | Role | For | Light | Dark |")
    rows = []
    for line in table.group(1).splitlines():
        row = ROLE_ROW.fullmatch(line.strip())
        if not row:
            raise AssertionError(f"README role table: this row is not | `role` | for | `light` | `dark` |: {line!r}")
        rows.append(row.groups())
    return unique((role, {"light": light, "dark": dark}) for role, light, dark in rows)


def contrast(first, second):
    """Return the WCAG 2 contrast ratio of two #RRGGBB colors, from 1 to 21."""

    def luminance(color):
        channels = (int(color[at : at + 2], 16) / 255 for at in (1, 3, 5))
        red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


class HelperTests(unittest.TestCase):
    def test_duplicate_names_are_refused(self):
        with self.assertRaisesRegex(AssertionError, "duplicate key 'rule'"):
            json.loads('{"rule": {}, "rule": {}}', object_pairs_hook=unique)
        with self.assertRaisesRegex(AssertionError, "duplicate key 'gray-2'"):
            css_colors("  --gray-2: #A8A093;\n  --gray-2: #6F685E;\n")

    def test_colors_are_read_under_the_names_the_roles_use(self):
        tokens = {"color": {"iron": {"value": "#1b1513"}, "oxide-ramp": {"300": "#E59B8A"}, "gray": {"1": "#D9D2C5"}}}
        self.assertEqual(json_colors(tokens), {"iron": "#1B1513", "oxide-300": "#E59B8A", "gray-1": "#D9D2C5"})
        css = ':root {\n  --iron: #1b1513;  /* text */\n  --oxide-300: #E59B8A;\n  --font-mono: "JetBrains Mono";\n}\n'
        self.assertEqual(css_colors(css), {"iron": "#1B1513", "oxide-300": "#E59B8A"})

    def test_contrast_follows_wcag(self):
        self.assertAlmostEqual(contrast("#000000", "#FFFFFF"), 21)
        self.assertAlmostEqual(contrast("#FFFFFF", "#000000"), 21)
        self.assertAlmostEqual(contrast("#6B2B20", "#6B2B20"), 1)
        # The lightest gray that passes 4.5:1 on white, and the next one, which fails.
        self.assertAlmostEqual(contrast("#767676", "#FFFFFF"), 4.54, places=2)
        self.assertAlmostEqual(contrast("#777777", "#FFFFFF"), 4.48, places=2)
        # One primary at a time: grays alone would pass with the three weights or the channels mixed up.
        self.assertAlmostEqual(contrast("#FF0000", "#FFFFFF"), 4.00, places=2)
        self.assertAlmostEqual(contrast("#00FF00", "#FFFFFF"), 1.37, places=2)
        self.assertAlmostEqual(contrast("#0000FF", "#FFFFFF"), 8.59, places=2)

    def test_readme_role_rows_are_all_read(self):
        table = "| Role | For | Light | Dark |\n| --- | --- | --- | --- |\n| `bg` | The page | `paper` | `iron` | \n\nText.\n"
        self.assertEqual(readme_roles(table), {"bg": {"light": "paper", "dark": "iron"}})
        with self.assertRaisesRegex(AssertionError, "ink-4"):
            readme_roles(table.replace("\n\n", "\n| `ink-4` | Disabled text | `gray-2` | none |\n\n"))
        with self.assertRaisesRegex(AssertionError, "duplicate key 'bg'"):
            readme_roles(table.replace("\n\n", "\n| `bg` | The page | `paper` | `iron` |\n\n"))


class BrandColorTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        tokens = json.loads((BRAND / "tokens.json").read_text(encoding="utf-8"), object_pairs_hook=unique)
        self.colors = json_colors(tokens)
        self.roles = tokens["role"]
        self.readme = (BRAND / "README.md").read_text(encoding="utf-8")

    def test_css_and_json_state_the_same_colors(self):
        self.assertTrue(self.colors, "tokens.json defines no colors")
        for name, value in self.colors.items():
            with self.subTest(color=name):
                self.assertTrue(HEX.fullmatch(value), f"{value!r} is not a color written as #RRGGBB")
        css = css_colors((BRAND / "tokens.css").read_text(encoding="utf-8"))
        self.assertEqual(css, self.colors, "tokens.css and tokens.json must state the same colors")

    def test_the_lead_color_is_a_step_of_its_ramp(self):
        # brand/README.md: "`oxide-700` is `oxide`."
        self.assertEqual(self.colors["oxide-700"], self.colors["oxide"])

    def test_every_role_names_a_defined_color_in_both_themes(self):
        self.assertTrue(self.roles, "tokens.json defines no roles")
        for role, entry in self.roles.items():
            with self.subTest(role=role):
                self.assertEqual(set(entry), {*THEMES, "use"})
                for theme in THEMES:
                    self.assertIn(entry[theme], self.colors, f"{role}'s {theme} value is not a color in tokens.json")

    def test_readme_role_table_matches_tokens_json(self):
        table = readme_roles(self.readme)
        stated = {role: {theme: entry.get(theme) for theme in THEMES} for role, entry in self.roles.items()}
        self.assertEqual(table, stated, "The README's role table and tokens.json must list the same roles and values")

    def test_readme_shows_only_hex_values_that_tokens_json_defines(self):
        shown = re.findall(r"`(#\w+)`", self.readme) + re.findall(r"#[0-9A-Fa-f]{6}\b", self.readme)
        self.assertTrue(shown, "The README shows no hex values written as `#RRGGBB`")
        undefined = {value.upper() for value in shown} - set(self.colors.values())
        self.assertEqual(undefined, set(), "Change these in the README with the tokens")

    def test_readme_color_table_gives_each_color_its_own_value(self):
        table = unique(COLOR_ROW.findall(self.readme))
        self.assertTrue(table, "The README's color table has no row written as | `token` | `#RRGGBB` |")
        for name, value in table.items():
            with self.subTest(color=name):
                self.assertEqual(value.upper(), self.colors.get(name), f"{name} in the README's color table")

    def test_text_keeps_the_contrast_the_readme_requires(self):
        for theme, (text, ground) in itertools.product(THEMES, TEXT_PAIRS):
            with self.subTest(theme=theme, text=text, ground=ground):
                ratio = contrast(self.colors[self.roles[text][theme]], self.colors[self.roles[ground][theme]])
                self.assertGreaterEqual(ratio, 4.5, f"{text} on {ground} in the {theme} theme")


if __name__ == "__main__":
    unittest.main()
