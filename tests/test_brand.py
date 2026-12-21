"""Check that the brand's colors agree in every file that states them.

Nothing in the repository generates one brand file from another. brand/tokens.css and
brand/tokens.json each state every color, tokens.json maps each role to a light and a dark color
by name, and brand/README.md repeats the roles and some of the hex values for people. These tests
catch an edit that reaches one copy and not the others, a role that names a color nobody defined,
and a color change that breaks the contrast the README requires.
"""

import json
import re
import unittest
from pathlib import Path

BRAND = Path(__file__).resolve().parents[1] / "brand"
HEX = re.compile(r"#[0-9A-F]{6}")
# A custom property in tokens.css whose value is a hex color, such as "--oxide-300: #E59B8A;".
CSS_COLOR = re.compile(r"^\s*--([a-z0-9-]+):\s*(#\w*)\s*;", re.MULTILINE)
# A row of the README's role table: | `role` | what it is for | `light` | `dark` |
ROLE_ROW = re.compile(r"^\| *`([a-z0-9-]+)` *\|[^|\n]+\| *`([a-z0-9-]+)` *\| *`([a-z0-9-]+)` *\|$", re.MULTILINE)
# brand/README.md: "Text in `ink`, `ink-2`, `ink-3` and `accent` must be at least 4.5:1 on `bg`
# and on `surface` in both themes."
TEXT_ROLES = ("ink", "ink-2", "ink-3", "accent")
GROUND_ROLES = ("bg", "surface")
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
    colors = {}
    for name, entry in tokens["color"].items():
        if "value" in entry:
            colors[name] = entry["value"].upper()
        else:
            group = name.removesuffix("-ramp")
            colors.update({f"{group}-{step}": value.upper() for step, value in entry.items()})
    return colors


def css_colors(text):
    return unique((name, value.upper()) for name, value in CSS_COLOR.findall(text))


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
        table = unique((role, {"light": light, "dark": dark}) for role, light, dark in ROLE_ROW.findall(self.readme))
        stated = {role: {theme: entry.get(theme) for theme in THEMES} for role, entry in self.roles.items()}
        self.assertEqual(table, stated, "The README's role table and tokens.json must list the same roles and values")

    def test_readme_shows_only_hex_values_that_tokens_json_defines(self):
        shown = {value.upper() for value in re.findall(r"`(#\w+)`", self.readme)}
        self.assertTrue(shown, "The README shows no hex values written as `#RRGGBB`")
        self.assertEqual(shown - set(self.colors.values()), set(), "Change these in the README with the tokens")

    def test_text_keeps_the_contrast_the_readme_requires(self):
        for theme in THEMES:
            for text in TEXT_ROLES:
                for ground in GROUND_ROLES:
                    with self.subTest(theme=theme, text=text, ground=ground):
                        ratio = contrast(self.colors[self.roles[text][theme]], self.colors[self.roles[ground][theme]])
                        self.assertGreaterEqual(ratio, 4.5, f"{text} on {ground} in the {theme} theme")


if __name__ == "__main__":
    unittest.main()
