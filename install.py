#!/usr/bin/env python3
"""Link selected agent skills and their prerequisites from this checkout.

Links always go into the shared ~/.agents/skills folder. They also go into the
skills folder of each detected agent that does not read the shared folder,
unless --no-detect is given, and into folders named with --agent or --into.
"""

import argparse
import os
import re
import stat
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
# The shared skills folder under the home folder. Every run links into it.
SHARED = ".agents/skills"
# Agents that do not read the shared folder: each one's skills folder under the
# home folder, the settings folders whose presence shows that the agent is set
# up, and the agent's name for messages.
AGENTS = {
    "claude": (".claude/skills", (".claude",), "Claude Code"),
    "antigravity": (".gemini/config/skills", (".gemini/config", ".gemini/antigravity"), "Antigravity IDE"),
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


def home_folder():
    """Return the home folder with any .. resolved, or explain why it cannot be found."""
    try:
        home = Path.home()
    except (KeyError, RuntimeError):
        # Python 3.12 and later raise RuntimeError. Earlier versions can raise KeyError.
        raise ValueError("Cannot find your home folder. Set HOME, then retry. Nothing changed.") from None
    return Path(os.path.abspath(home))


def settings_state(path):
    """Say whether an agent's settings folder is "found", "absent", or "unreadable"."""
    try:
        is_folder = stat.S_ISDIR(os.stat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return "absent"
    except OSError:
        # Without access to a folder above it, there is no telling whether it exists.
        return "unreadable"
    if not is_folder:
        return "absent"
    return "found" if os.access(path, os.R_OK | os.X_OK) else "unreadable"


def detect_agents(home, skip=()):
    """Return the agents outside skip whose settings folder is here, and those that could not be checked.

    The second result maps each agent that could not be checked to a settings folder
    that could not be read. A file in place of a settings folder does not count.
    """
    found, unreadable = [], {}
    for name, (_, markers, _) in AGENTS.items():
        if name in skip:
            continue
        states = {home / marker: settings_state(home / marker) for marker in markers}
        if "found" in states.values():
            found.append(name)
        elif "unreadable" in states.values():
            unreadable[name] = next(path for path, state in states.items() if state == "unreadable")
    return found, unreadable


def skill_folders(home, agents=(), extra=()):
    """Return the folders to link into, once each, and the other spellings folded into them.

    The shared folder comes first, then the given agents' folders, then the extra
    folders, which may be relative or start with ~. Raises ValueError for an extra
    folder that is blank or names a home folder that cannot be found. install()
    checks the folders themselves.
    """
    folders = [home / SHARED, *(home / AGENTS[name][0] for name in agents)]
    for value in extra:
        if not value.strip():
            raise ValueError("--into needs a folder path. Nothing changed.")
        try:
            folders.append(Path(value).expanduser())
        except (KeyError, RuntimeError):
            raise ValueError(f"Cannot find the home folder named in --into {value!r}. Nothing changed.") from None
    kept = {}
    aliases = {}
    for folder in folders:
        # Resolve .. by name, as cd does. Otherwise the rest of the path after a ..
        # could pass through a skill linked earlier in the run, into this checkout.
        folder = Path(os.path.abspath(folder))
        # Symlinked spellings of one folder would otherwise plan the same link twice.
        # install() handles aliases realpath cannot see, such as letter case.
        first = kept.setdefault(os.path.realpath(folder), folder)
        if folder != first:
            aliases[folder] = first
    return list(kept.values()), list(aliases.items())


def install(selected, destinations, dry_run=False):
    """Link the selected skills and their prerequisites into each destination folder.

    The whole request is checked before anything is written. It is refused when a
    destination or a folder above it is not a directory, when a destination lies
    inside this checkout's skills folder or inside another destination, when a
    skill file is missing or from another release, when an entry with a skill's
    name is anything but a link to this checkout, or when a folder to be written
    is not writable.
    """
    real_skills = Path(os.path.realpath(SKILLS))
    planned = {destination: Path(os.path.realpath(destination)) for destination in destinations}
    for destination, real in planned.items():
        for directory in (*reversed(destination.parents), destination):
            if (directory.is_symlink() or directory.exists()) and not directory.is_dir():
                raise ValueError(f"Expected a usable directory at {directory}. Nothing changed.")
        # Links in this checkout's skills folder are the skills themselves. Anywhere
        # below it, links would be written into the skills.
        if real != real_skills and real.is_relative_to(real_skills):
            raise ValueError(f"{destination} is inside this checkout's skills folder. "
                             "Choose a folder outside it. Nothing changed.")
        for other, other_real in planned.items():
            # A folder inside another could pass through a skill linked there earlier in the run.
            if real != other_real and real.is_relative_to(other_real):
                raise ValueError(f"{destination} is inside {other}. Choose separate folders. Nothing changed.")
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
        sources.append(source)

    pending = []
    for destination in destinations:
        for source in sources:
            link = destination / source.name
            # A real folder can only match the source when it is the source, reached
            # through a skills folder that links to this checkout.
            if link.is_dir() and link.samefile(source):
                print(f"Already linked  {link}")
            elif link.is_symlink() or link.exists():
                target = f", which links to {os.readlink(link)}" if link.is_symlink() else ""
                raise ValueError(
                    f"Existing installation at {link}{target}. Nothing changed. "
                    "Compare it with this checkout and move it outside the skills "
                    "directory if you want to switch, then retry."
                )
            else:
                pending.append((link, source))
    for folder in dict.fromkeys(link.parent for link, _ in pending):
        nearest = next(path for path in (folder, *folder.parents) if path.exists())
        if not os.access(nearest, os.W_OK | os.X_OK):
            raise ValueError(f"Cannot create links in {folder} because {nearest} is not writable. Nothing changed.")

    if dry_run:
        for link, source in pending:
            print(f"Would link      {link} -> {source}")
        return
    linked = False
    for link, source in pending:
        now = Path(os.path.realpath(link.parent))
        if now != planned[link.parent]:
            # Letter case can hide from the checks above that one folder is inside another.
            raise ValueError(f"{link.parent} now leads to {now} through a link made earlier in this run. "
                             "The links listed above remain. Choose separate folders, then rerun.")
        try:
            link.parent.mkdir(parents=True, exist_ok=True)
            # An exclusive create also protects a path added since the check above.
            link.symlink_to(source, target_is_directory=True)
        except OSError as exc:
            # Another spelling of a folder linked earlier in this run lands here.
            if (isinstance(exc, FileExistsError) and link.is_symlink() and link.is_dir()
                    and link.samefile(source)):
                print(f"Already linked  {link}")
                continue
            if not linked:
                raise
            # Prerequisites are linked first, so earlier links stay usable and rerunning resumes.
            raise OSError(f"{exc}. The links listed above remain. Rerun after fixing this.") from exc
        linked = True
        print(f"Linked          {link} -> {source}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("skills", nargs="*", metavar="SKILL",
                        help=f"Choose from {', '.join(REQUIRES)}. Omit to install all.")
    parser.add_argument("--agent", action="append", default=[], choices=(*AGENTS, "all"),
                        help="Also link into this agent's skills folder even if it was not detected: "
                             "claude (~/.claude/skills), antigravity for the Antigravity IDE "
                             "(~/.gemini/config/skills), or all for both. Repeatable.")
    parser.add_argument("--into", action="append", default=[], metavar="FOLDER",
                        help="Also link into this skills folder, for any other agent. Repeatable.")
    parser.add_argument("--no-detect", action="store_true",
                        help="Skip detected agent folders. Use only the shared folder and those named "
                             "with --agent or --into.")
    parser.add_argument("--dry-run", action="store_true", help="Check and preview without writing.")
    args = parser.parse_args()
    requested = list(AGENTS) if "all" in args.agent else args.agent
    try:
        home = home_folder()
        found, unreadable = ([], {}) if args.no_detect else detect_agents(home, skip=requested)
        folders, aliases = skill_folders(home, [*found, *requested], args.into)
        notes = {home / AGENTS[name][0]: f" ({AGENTS[name][2]} detected; skip with --no-detect)"
                 for name in found}
        for folder in folders:
            print(f"Skills folder   {folder}{notes.get(folder, '')}")
        for alias, folder in aliases:
            print(f"Skills folder   {alias} (same as {folder})")
        for name, settings in unreadable.items():
            print(f"Skipped folder  {home / AGENTS[name][0]} "
                  f"(cannot read {settings}; use --agent {name} to include it)")
        install(args.skills or REQUIRES, folders, args.dry_run)
    except (OSError, RuntimeError, ValueError) as exc:
        # Keep the error after the lines printed so far when both streams share a pipe.
        if sys.stdout:
            try:
                sys.stdout.flush()
            except (OSError, ValueError):
                pass  # Standard output is closed or gone. The error still reaches standard error.
        print(f"Installation stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
