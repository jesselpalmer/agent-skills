# ruff: noqa: F821 - conditions.py supplies Replace and Move
"""Moves how to read npm's output out of the text that every ecosystem's run loads."""

SKILL = "deps"
WHY = "How to query npm and read its answers loads only for npm projects. The privacy and isolation rules always load."
EDITS = [
    Move(
        "deps/SKILL.md",
        start="4. For npm, check each independent lockfile",
        end="7. For deprecation coverage, check resolved versions",
        to="deps/references/npm-evidence.md",
        title="Collecting evidence with npm",
        pointer="4. For npm, read [npm evidence](references/npm-evidence.md) before running a command or drawing a "
        "conclusion. Its listings, audits and drift checks can each succeed while covering nothing. If that file is "
        "missing, report npm coverage as unknown and hold decisions that depend on it.",
    ),
]
