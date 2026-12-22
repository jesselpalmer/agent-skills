# ruff: noqa: F821 - conditions.py supplies Replace and Move
"""Lets the lead choose how to repair and split work. Compare it only after coordinate-reuse."""

SKILL = "coordinate"
WHY = "The lead decides from the evidence whether to reuse a worker, start a fresh fixer, split the work or wait."
EDITS = [
    Replace(
        "coordinate/SKILL.md",
        "Use a fresh worker for implementation and a fresh fixer for each repair round.",
        "Use a fresh worker for implementation. For each repair, and whenever an item stalls, choose whether to continue "
        "with the same worker, start a fresh fixer, split the item, or put the capacity elsewhere. Decide from "
        "evidence: whether there is a working reproduction, conflicting explanations, repeated failures on one "
        "approach, changed scope, what a newcomer would have to relearn, and the budget left. After two failed rounds "
        "on one approach, change something. Record the choice and its reason in one line. Pass on the full finding, "
        "its location, failure scenario and evidence. Leave out who reported it and every other verdict. A kept "
        "worker counts in the pool. A split item keeps its original limits and one writer per checkout, and its parts "
        "are verified together. A worker or fixer never reviews any item in the run.",
    ),
    Replace(
        "coordinate/SKILL.md",
        "Keep the original deadline and consumed allowances.",
        "Keep the original deadline, consumed allowances and way of choosing repairs, also when another skill calls.",
    ),
    Replace(
        "coordinate/SKILL.md",
        "Release finished agents and refill slots immediately.",
        "Release finished agents and refill slots immediately. A worker whose candidate awaits its review isn't "
        "finished. Keep it unless its slot is needed for that review.",
    ),
]
