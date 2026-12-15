#!/usr/bin/env python3
"""Link selected agent skills and their prerequisites from this checkout.

Links always go into the shared ~/.agents/skills folder. They also go into the
skills folder of each detected agent that does not read the shared folder,
unless --no-detect is given, and into folders named with --agent or --into.
"""

import argparse
import os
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
# Skills folders under the home directory, the folders whose presence shows that
# an agent is set up, and the agent's name for messages. The shared folder is
# always used. An agent's folder is added when detected or requested.
TARGETS = {
    "shared": (".agents/skills", (), "shared"),
    "claude": (".claude/skills", (".claude",), "Claude Code"),
    "antigravity": (".gemini/config/skills", (".gemini/config", ".gemini/antigravity"), "Antigravity IDE"),
}
AGENTS = tuple(name for name in TARGETS if name != "shared")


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


def detected_agents(home):
    """Name each agent whose settings folder exists. An unreadable folder counts as absent."""
    return [name for name in AGENTS
            if any(os.path.isdir(home / marker) for marker in TARGETS[name][1])]


def skill_folders(home, agents=(), extra=()):
    """Return the folders to link into, once each, and the other spellings folded into them.

    The shared folder comes first, then the given agents' folders, then extra folders.
    """
    folders = [home / TARGETS[name][0] for name in ("shared", *agents)]
    for value in extra:
        if not value.strip():
            raise ValueError("--into needs a folder path. Nothing changed.")
        try:
            folders.append(Path(value).expanduser().absolute())
        except RuntimeError:
            raise ValueError(f"Cannot find the home folder named in --into {value!r}. Nothing changed.") from None
    unique = {}
    aliases = []
    for folder in folders:
        # Symlinked or relative spellings of one folder would otherwise plan the same
        # link twice. install() handles aliases realpath cannot see, such as letter case.
        key = os.path.realpath(folder)
        if key not in unique:
            unique[key] = folder
        elif folder != unique[key]:
            aliases.append((folder, unique[key]))
    checkout = os.path.realpath(SKILLS.parent)
    for key, folder in unique.items():
        # Links in the checkout's own skills folder are the skills themselves. Anywhere
        # else in the checkout, or inside another destination, a link would be
        # written into the checkout through a link created earlier in the run.
        if key != os.path.realpath(SKILLS) and (key == checkout or key.startswith(checkout + os.sep)):
            raise ValueError(f"{folder} is inside this checkout. Choose a folder outside it. Nothing changed.")
        for other_key, other in unique.items():
            if key.startswith(other_key.rstrip(os.sep) + os.sep):
                raise ValueError(f"{folder} is inside {other}. Choose separate folders. Nothing changed.")
    return list(unique.values()), aliases


def writable_ancestor(folder):
    """Return the nearest existing folder at or above folder, and whether links can be made there."""
    nearest = next(path for path in (folder, *folder.parents) if path.exists())
    return nearest, os.access(nearest, os.W_OK | os.X_OK)


def install(selected, destinations, dry_run=False):
    # Check the entire request before creating even the destination directories.
    for destination in destinations:
        for directory in (*reversed(destination.parents), destination):
            if (directory.is_symlink() or directory.exists()) and not directory.is_dir():
                raise ValueError(f"Expected a usable directory at {directory}. Nothing changed.")
    sources = []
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
        sources.append((name, source))

    pending = []
    for destination in destinations:
        for name, source in sources:
            link = destination / name
            # A real folder can only match the source when it is the source, reached
            # through a skills folder that links to this checkout.
            if link.is_dir() and link.samefile(source):
                print(f"Already linked  {link}")
            elif link.is_symlink() or link.exists():
                raise ValueError(
                    f"Existing installation at {link}. Nothing changed. "
                    "Compare it with this checkout and move it outside the skills "
                    "directory if you want to switch, then retry."
                )
            else:
                pending.append((link, source))
    for folder in dict.fromkeys(link.parent for link, _ in pending):
        nearest, writable = writable_ancestor(folder)
        if not writable:
            raise ValueError(f"Cannot create links in {folder} because {nearest} is not writable. Nothing changed.")

    if dry_run:
        for link, source in pending:
            print(f"Would link      {link} -> {source}")
        return
    linked = 0
    for link, source in pending:
        try:
            link.parent.mkdir(parents=True, exist_ok=True)
            # An exclusive create also protects a path added since the check above.
            link.symlink_to(source, target_is_directory=True)
        except FileExistsError:
            # Another spelling of a folder linked earlier in this run lands here.
            if link.is_symlink() and link.samefile(source):
                print(f"Already linked  {link}")
                continue
            raise
        except OSError as exc:
            if not linked:
                raise
            # Prerequisites are linked first, so earlier links stay usable and rerunning resumes.
            raise OSError(f"{exc}. The links listed above remain. Rerun after fixing this.") from exc
        linked += 1
        print(f"Linked          {link} -> {source}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("skills", nargs="*", metavar="SKILL",
                        help=f"Choose from {', '.join(REQUIRES)}. Omit to install all.")
    parser.add_argument("--agent", action="append", default=[], choices=(*AGENTS, "all"),
                        help="Also link into this agent's skills folder even if it was not detected: "
                             "claude (~/.claude/skills) or antigravity, the Antigravity IDE "
                             "(~/.gemini/config/skills). Repeatable.")
    parser.add_argument("--into", action="append", default=[], metavar="FOLDER",
                        help="Also link into this skills folder, for any other agent. Repeatable.")
    parser.add_argument("--no-detect", action="store_true",
                        help="Skip detected agent folders. Use only the shared folder and those named "
                             "with --agent or --into.")
    parser.add_argument("--dry-run", action="store_true", help="Check and preview without writing.")
    args = parser.parse_args()
    home = Path.home()
    requested = AGENTS if "all" in args.agent else args.agent
    detected = [] if args.no_detect else [name for name in detected_agents(home) if name not in requested]
    try:
        folders, aliases = skill_folders(home, [*detected, *requested], args.into)
        notes = {home / TARGETS[name][0]: f" ({TARGETS[name][2]} detected; skip with --no-detect)"
                 for name in detected}
        for folder in folders:
            print(f"Skills folder   {folder}{notes.get(folder, '')}")
        for alias, folder in aliases:
            print(f"Skills folder   {alias} (same as {folder})")
        install(args.skills or REQUIRES, folders, args.dry_run)
    except (OSError, RuntimeError, ValueError) as exc:
        # Keep the error after the lines printed so far when both streams share a pipe.
        sys.stdout.flush()
        print(f"Installation stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
