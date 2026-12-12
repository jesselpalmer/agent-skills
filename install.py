#!/usr/bin/env python3
"""Link selected Codex skills and their prerequisites from this checkout."""

import argparse
import re
import sys
from pathlib import Path


SKILLS = Path(__file__).resolve().parent / "skills"
REQUIRES = {
    "start-task": (),
    "panel": (),
    "prune": (),
    "ship": ("panel", "prune"),
    "coordinate": ("ship",),
    "deps": ("coordinate",),
    "triage": (),
    "reconcile": (),
    "backlog": ("reconcile",),
    "coverage": ("triage", "ship", "coordinate", "panel", "ci", "wrap"),
    "ci": ("coordinate",),
    "ready": (),
    "design": ("panel",),
    "retro": (),
    "wrap": ("prune",),
    "release": ("ship", "panel"),
    "do-the-things": ("reconcile", "triage", "coordinate", "wrap", "backlog", "design", "coverage"),
}


def installation_order(selected):
    """Visit prerequisites first, including each shared dependency once."""
    ordered = []
    visiting = set()

    def visit(name):
        if name in ordered:
            return
        if name in visiting:
            raise ValueError(f"Circular skill dependency at {name}")
        if name not in REQUIRES:
            raise ValueError(f"Unknown skill {name!r}. Choose from {', '.join(REQUIRES)}")
        visiting.add(name)
        for required in REQUIRES[name]:
            visit(required)
        visiting.remove(name)
        ordered.append(name)

    for name in selected:
        visit(name)
    return ordered


def workflow_version(source):
    # This checkout uses a single quoted version line in each skill header.
    # Only read that convention here so installation needs no YAML dependency.
    header = (source / "SKILL.md").read_text(encoding="utf-8").split("\n---\n", 1)[0]
    match = re.search(r'^  workflow-version: "([0-9]+)"$', header, re.MULTILINE)
    if not match:
        raise ValueError(f"Missing workflow version in {source / 'SKILL.md'}")
    return match.group(1)


def install(selected, destination, dry_run=False):
    # Check the entire request before creating even the destination directory.
    for directory in (*reversed(destination.parents), destination):
        if (directory.is_symlink() or directory.exists()) and not directory.is_dir():
            raise ValueError(f"Expected a usable directory at {directory}. Nothing changed.")
    pending = []
    version = None
    for name in installation_order(selected):
        source = SKILLS / name
        files = [source / "SKILL.md", source / "agents" / "openai.yaml"]
        if name == "prune":
            files.append(source / "scripts" / "delete_local.py")
        for file in files:
            if not file.is_file() or file.resolve() != file:
                raise ValueError(f"Expected a regular file in this checkout at {file}")
        current = workflow_version(source)
        if version is not None and current != version:
            raise ValueError(f"Incompatible workflow version in {source}. Use one complete release.")
        version = current
        link = destination / name
        if link.is_symlink() and link.is_dir() and link.samefile(source):
            print(f"Already linked  {link}")
        elif link.is_symlink() or link.exists():
            raise ValueError(
                f"Existing installation at {link}. Nothing changed. "
                "Compare it with this checkout and move it outside the skills "
                "directory if you want to switch, then retry."
            )
        else:
            pending.append((link, source))

    if dry_run:
        for link, source in pending:
            print(f"Would link      {link} -> {source}")
        return
    if pending:
        destination.mkdir(parents=True, exist_ok=True)
    for link, source in pending:
        # An exclusive create also protects a path added since the check above.
        # On an I/O failure, earlier links stay usable and rerunning resumes.
        link.symlink_to(source, target_is_directory=True)
        print(f"Linked          {link} -> {source}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skills", nargs="*", metavar="SKILL",
                        help=f"Choose from {', '.join(REQUIRES)}. Omit to install all.")
    parser.add_argument("--dry-run", action="store_true", help="Check and preview without writing.")
    args = parser.parse_args()
    try:
        install(args.skills or REQUIRES, Path.home() / ".agents" / "skills", args.dry_run)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Installation stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
