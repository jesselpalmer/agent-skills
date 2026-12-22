# ruff: noqa: F821 - conditions.py supplies Replace and Move
"""Moves checks that only some changes need out of the text that every review loads."""

SKILL = "panel"
WHY = "Checks for three specific kinds of change load only when a target has one of them."
EDITS = [
    Move(
        "panel/SKILL.md",
        start="When a fix changes how input is interpreted, ask",
        end="If a requested perspective is unavailable, disclose",
        to="panel/references/change-patterns.md",
        title="Questions for particular kinds of change",
        pointer="When a change alters how input is interpreted, narrows a set of eligible options, or adds a dimension "
        "to a cache key, read [change patterns](references/change-patterns.md) and add its question to the brief. If "
        "that file is missing, ask about the same risk in your own words.",
    ),
]
