"""Run skill-validator's offline checks on every skill and fail on any warning or error.

skill-validator (https://github.com/agent-ecosystem/skill-validator) checks structure,
frontmatter, token budgets, code fences and keyword-list descriptions. It also rates
cross-language contamination (instructions that mix unrelated languages or tools) without
failing on it; this script fails on a high rating. Two of its findings conflict with how
Codepail is built, so this script sets them aside:

- agents/openai.yaml is Codex's per-skill metadata, so agents/ is an allowed directory.
- Skills link to sibling skills (../panel/SKILL.md) on purpose, and install.py installs them
  side by side. A link that escapes the skill is accepted only when it names a sibling's
  SKILL.md that exists. tests/test_skills.py checks that every relative link resolves.

Uses only the standard library. CI installs the pinned skill-validator first.

    python3 scripts/run_skill_validator.py                      # $SKILL_VALIDATOR, else PATH
    python3 scripts/run_skill_validator.py --bin ~/go/bin/skill-validator
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIBLING_LINK = re.compile(r"^internal link escapes skill directory: \.\./([a-z0-9-]+)/SKILL\.md$")
# skill-validator exits 0 when clean, 1 on errors and 2 on warnings only. Anything else
# (3 is its usage error, which includes finding no skills) means it did not check.
CHECKED = (0, 1, 2)
TIMEOUT = 300


def skill_reports(report):
    """Return the per-skill reports from check's JSON, which skips the list for a single skill."""
    if "skills" in report:
        return report["skills"]
    return [report]


def findings(report, skills_root):
    """Split problems into (reported, accepted) lists of (skill, level, message, file).

    Raises ValueError when the results don't add up to the tool's own error and warning
    counts, so a finding in a shape this script doesn't know can't pass unseen.
    """
    reported, accepted = [], []
    for skill in skill_reports(report):
        name = Path(skill["skill_dir"]).name
        listed = sum(result["level"] in ("warning", "error") for result in skill["results"])
        if listed != skill["errors"] + skill["warnings"]:
            raise ValueError(f"{name}: {skill['errors']} errors and {skill['warnings']} warnings, {listed} in results")
        # Reference files are rated together, and one by one only with --per-file.
        ratings = [("SKILL.md", skill.get("contamination_analysis"))]
        ratings.append(("references", skill.get("references_contamination_analysis")))
        ratings += [
            (ref.get("file"), ref.get("contamination_analysis")) for ref in skill.get("reference_reports") or []
        ]
        for file, contamination in ratings:
            if (contamination or {}).get("contamination_level") == "high":
                score = contamination.get("contamination_score")
                reported.append((name, "error", f"high cross-language contamination (score {score})", file))
        for result in skill["results"]:
            if result["level"] not in ("warning", "error"):
                continue
            item = (name, result["level"], result["message"], result.get("file"))
            sibling = SIBLING_LINK.match(result["message"])
            if sibling and sibling.group(1) != name and (skills_root / sibling.group(1) / "SKILL.md").is_file():
                accepted.append(item)
            else:
                reported.append(item)
    return reported, accepted


def annotation(level, path, message):
    """Format a GitHub Actions workflow command, escaping what the format requires."""
    message = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    path = path.replace("%", "%25").replace(",", "%2C").replace(":", "%3A")
    return f"::{level} file={path}::{message}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--bin",
        default=os.environ.get("SKILL_VALIDATOR", "skill-validator"),
        help="the skill-validator binary (default: $SKILL_VALIDATOR, else skill-validator on PATH)",
    )
    parser.add_argument("--skills", type=Path, default=ROOT / "skills", help="folder holding one folder per skill")
    args = parser.parse_args(argv)
    skills_root = args.skills.resolve()
    expected = sorted(p.parent.name for p in skills_root.glob("*/SKILL.md"))
    if not expected:
        print(f"error: no skills found in {skills_root}", file=sys.stderr)
        return 1

    command = [args.bin, "check", "-o", "json", "--allow-dirs", "agents", str(skills_root)]
    try:
        run = subprocess.run(
            command, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT
        )
    except subprocess.TimeoutExpired:
        print(f"error: {args.bin} did not finish in {TIMEOUT} seconds", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: could not run {args.bin}: {error}", file=sys.stderr)
        return 1
    if run.stderr.strip():
        print(run.stderr.strip(), file=sys.stderr)
    if run.returncode not in CHECKED:
        print(f"error: {args.bin} exited with {run.returncode}", file=sys.stderr)
        return 1
    try:
        report = json.loads(run.stdout)
        checked = sorted(Path(skill["skill_dir"]).name for skill in skill_reports(report))
        reported, accepted = findings(report, skills_root)
    except (ValueError, KeyError, TypeError) as error:
        print(f"error: could not read {args.bin}'s JSON report: {error}", file=sys.stderr)
        return 1
    if checked != expected:
        missing = ", ".join(sorted(set(expected) - set(checked))) or "none"
        extra = ", ".join(sorted(set(checked) - set(expected))) or "none"
        print(
            f"error: {args.bin} checked {len(checked)} skills, expected {len(expected)} "
            f"(missing: {missing}; unexpected: {extra})",
            file=sys.stderr,
        )
        return 1
    if run.returncode != 0 and not reported and not accepted:
        print(f"error: {args.bin} exited with {run.returncode} but listed no problems", file=sys.stderr)
        return 1

    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    for name, level, message, file in reported:
        print(f"{name}: {level}: {message}")
        if annotate:
            path = skills_root / name / (file or "SKILL.md")
            if ROOT in path.parents:
                path = path.relative_to(ROOT)
            print(annotation(level, str(path), message))
    print(
        f"skill-validator checked {len(checked)} skills: {len(reported)} problems, "
        f"{len(accepted)} sibling skill links accepted"
    )
    return 1 if reported else 0


if __name__ == "__main__":
    sys.exit(main())
