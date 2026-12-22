# ruff: noqa: F821 - conditions.py supplies Replace and Move
"""Moves the test setups for saving and recovery out of the text that every coverage run loads."""

SKILL = "coverage"
WHY = "Setups for in-flight edits and recovery load only when the code saves state. The rule itself always loads."
EDITS = [
    Move(
        "coverage/SKILL.md",
        start="- Make the fixture reproduce the failure window.",
        end="- Keep changes focused on tests and necessary fixtures.",
        to="coverage/references/saving-and-recovery.md",
        title="Testing edits in flight, checkpoints and recovery",
        pointer="- Where code saves, retries or resumes, observe the state at each commit boundary, test an edit made while a "
        "save is in flight, and verify recovery with a fresh instance. Read [saving and recovery](references/saving-and-recovery.md) for how to set that up. "
        "If that file is missing, keep to this rule.",
    ),
]
