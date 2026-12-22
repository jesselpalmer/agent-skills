#!/usr/bin/env python3
"""Link selected agent skills and their prerequisites from this checkout.

Links always go into the shared ~/.agents/skills folder. They also go into the
folders of agents named with --agent, into any folders given with --into, and,
unless --no-detect is given, into the skills folder of each detected agent that
does not read the shared folder.
"""

import argparse
import errno
import hashlib
import os
import pwd
import re
import stat
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

SKILLS = Path(__file__).resolve().parent / "skills"
REQUIRES = {
    "start-task": (),
    "panel": (),
    "prune": (),
    "deliver": ("panel", "prune"),
    "coordinate": ("deliver",),
    "deps": ("coordinate",),
    "triage": (),
    "reconcile": (),
    "backlog": ("reconcile",),
    "coverage": ("triage", "deliver", "coordinate", "panel", "ci", "wrap"),
    "ci": ("coordinate",),
    "ready": (),
    "design": ("panel",),
    "retro": (),
    "wrap": ("prune",),
    "release": ("deliver", "panel"),
    "do-the-things": ("reconcile", "triage", "coordinate", "wrap", "backlog", "design", "coverage"),
}
# Scripts that a skill runs. Each has a line in SHA256SUMS beside it.
HELPERS = {"prune": ("delete_local.py", "assess.py"), "deliver": ("delivery.py",)}
# The shared skills folder under the home folder. Every run includes it.
SHARED = ".agents/skills"
# Errors that mean nothing usable is at a path: it is missing, a folder above it is a file, or a
# link on the way leads nowhere or around in a loop.
MISSING = (errno.ENOENT, errno.ENOTDIR, errno.ELOOP)


class Agent(NamedTuple):
    """An agent, or one form of it, that does not read the shared folder. Paths are under the
    home folder."""

    folder: str  # Its skills folder.
    markers: tuple  # Settings folders whose presence shows that the agent is set up.
    label: str  # Its name in messages.


# Checked in December 2026. Antigravity's app, CLI and IDE all read
# ~/.gemini/config/skills, but only the IDE does not also read ~/.agents/skills.
# The antigravity entry's markers match any of the three, not only the IDE.
# ~/.gemini/antigravity is the IDE's older settings folder.
AGENTS = {
    "claude": Agent(".claude/skills", (".claude",), "Claude Code"),
    "antigravity": Agent(".gemini/config/skills", (".gemini/config", ".gemini/antigravity"), "Antigravity"),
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
    # This checkout uses one double-quoted version line in each skill header.
    # Only read that convention here so installation needs no YAML dependency.
    file = source / "SKILL.md"
    try:
        header = file.read_text(encoding="utf-8").split("\n---\n", 1)[0]
    except UnicodeDecodeError as exc:
        raise ValueError(f"Cannot read {file} as UTF-8: {exc.reason}") from None
    match = re.search(r'^  workflow-version: "([0-9]+)"$', header, re.MULTILINE)
    if not match:
        raise ValueError(f"Missing workflow version in {file}")
    return match.group(1)


def discard(stream):
    """Send the rest of a standard stream nowhere."""
    os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())


def say(label, text):
    """Print a progress line, padding the label so the text lines up. If the output cannot be
    written any more, carry on without it."""
    try:
        # Flushing keeps each line ahead of any error printed to standard error.
        print(f"{label:<15} {text}", flush=True)
    except OSError as exc:
        # Send later lines nowhere. Otherwise each one would fail again, and when output is
        # buffered, as it is by default, Python's last flush at exit would fail too, printing an
        # error and ending the run with status 120.
        discard(sys.stdout)
        if isinstance(exc, BrokenPipeError):
            # A reader that stopped early, such as head, needs no notice.
            return
        try:
            print(f"Progress output stopped. {exc}. The run continues without it.", file=sys.stderr)
        except OSError:
            # With nowhere left to report anything, the exit status still tells how the run ended.
            discard(sys.stderr)


def home_folder():
    """Return the home folder with any .. resolved, or explain why it cannot be used."""
    home = os.environ.get("HOME")
    if home is None:
        try:
            home = pwd.getpwuid(os.getuid()).pw_dir
        except KeyError:
            raise ValueError("Cannot find your home folder. Set HOME, then retry. Nothing changed.") from None
    if not os.path.isabs(home):
        raise ValueError(f"The home folder {home!r} is not a full path. Set HOME to one, then retry. Nothing changed.")
    return Path(os.path.abspath(home))


def settings_state(path):
    """Say whether an agent's settings folder is "found", "absent", or "unreadable"."""
    try:
        is_folder = stat.S_ISDIR(os.stat(path).st_mode)
    except OSError as exc:
        # Without access to a folder above it, there is no telling whether it exists.
        return "absent" if exc.errno in MISSING else "unreadable"
    if not is_folder:
        return "absent"
    return "found" if os.access(path, os.R_OK | os.X_OK) else "unreadable"


def detect_agents(home, skip=()):
    """Return the agents outside skip with a readable settings folder under home, and the rest
    whose settings folder could not be read, each mapped to the first such folder."""
    found, unreadable = [], {}
    for name, agent in AGENTS.items():
        if name in skip:
            continue
        paths = [home / marker for marker in agent.markers]
        states = [settings_state(path) for path in paths]
        if "found" in states:
            found.append(name)
        elif "unreadable" in states:
            unreadable[name] = paths[states.index("unreadable")]
    return found, unreadable


def skill_folders(home, agents=(), extra=()):
    """Return the folders to link into, once each, and a map from each other spelling to the
    folder it was folded into.

    The shared folder comes first, then the given agents' folders, then the extra
    folders, which may be relative or start with ~. Raises ValueError for an extra
    folder that is blank, names a home folder that cannot be found, or is relative
    while the current folder no longer exists. install() checks the folders themselves.
    """
    folders = [home / SHARED, *(home / AGENTS[name].folder for name in agents)]
    for value in extra:
        if not value.strip():
            raise ValueError("--into needs a folder path. Nothing changed.")
        try:
            # Resolve .. by name, as cd does. Otherwise the rest of the path after a ..
            # could pass through a skill linked earlier in the run, into this checkout.
            folders.append(Path(os.path.abspath(Path(value).expanduser())))
        except (KeyError, RuntimeError):
            raise ValueError(f"Cannot find the home folder named in --into {value!r}. Nothing changed.") from None
        except FileNotFoundError:
            raise ValueError(
                f"Cannot place --into {value!r} because the current folder no longer exists. Nothing changed."
            ) from None
    kept = {}
    aliases = {}
    for folder in folders:
        # Symlinked spellings of one folder would otherwise plan the same link twice.
        # install() handles aliases realpath cannot see, such as letter case.
        first = kept.setdefault(os.path.realpath(folder), folder)
        if folder != first:
            aliases[folder] = first
    return list(kept.values()), aliases


def same_folder(path, folder):
    """Say whether path is folder, comparing the folders themselves. That also matches spellings
    realpath keeps, such as another letter case. A path that cannot be checked is not folder."""
    try:
        return os.path.samefile(path, folder)
    except OSError:
        return False


def checked_destinations(destinations):
    """Refuse destinations where the folder or one above it exists as something other than a
    directory, or that lie inside this checkout's skills folder or inside one another. A
    destination that is this checkout's skills folder skips the last two checks, since every
    skill is already in place there. Return a map from each destination to its real path."""
    planned = {destination: Path(os.path.realpath(destination)) for destination in destinations}
    for destination, real in planned.items():
        for directory in (*reversed(destination.parents), destination):
            if os.path.lexists(directory) and not os.path.isdir(directory):
                target = f", which links to {os.readlink(directory)}" if os.path.islink(directory) else ""
                raise ValueError(f"Expected a usable directory at {directory}{target}. Nothing changed.")
        if same_folder(real, SKILLS):
            # Every skill is already in place there, so nothing will be written into it.
            continue
        # Below this checkout's skills folder, links would be written into the skills.
        if any(same_folder(folder, SKILLS) for folder in real.parents):
            raise ValueError(
                f"{destination} is inside this checkout's skills folder. Choose a folder outside it. Nothing changed."
            )
        for other, other_real in planned.items():
            # A folder inside another could pass through a skill linked there earlier in the run.
            if other_real in real.parents:
                raise ValueError(f"{destination} is inside {other}. Choose separate folders. Nothing changed.")
    return planned


def check_helpers(helpers):
    """Refuse helper scripts that differ from the list published with them, as a damaged or
    half-updated checkout has. The list can't show who wrote a file, only that the two match."""
    for file in helpers:
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        if f"{digest}  {file.name}" not in (file.parent / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
            raise ValueError(
                f"{file} does not match its line in SHA256SUMS. Use one complete release. "
                "If you changed the script yourself, run python3 scripts/update_checksums.py."
            )


def checked_sources(selected):
    """Return the folders of the selected skills and their prerequisites, prerequisites first,
    after checking that each has its files in this checkout and that all share one workflow version."""
    sources = []
    version = None
    for name in installation_order(selected):
        source = SKILLS / name
        files = [source / "SKILL.md", source / "agents" / "openai.yaml"]
        helpers = [source / "scripts" / helper for helper in HELPERS.get(name, ())]
        if helpers:
            files += [*helpers, source / "scripts" / "SHA256SUMS"]
        for file in files:
            # When a folder above the file cannot be searched, Path.is_file() answers no on Python
            # 3.14 and later and raises on 3.9 to 3.13. Name that cause on every version.
            try:
                regular = stat.S_ISREG(os.stat(file).st_mode)
            except OSError as exc:
                if exc.errno not in MISSING:
                    # Checking a file needs no access to the file itself, only to the folders above it.
                    denied = isinstance(exc, PermissionError)
                    advice = " Make sure you can cd into every folder above it." if denied else ""
                    raise ValueError(
                        f"Cannot check {file} in this checkout: {exc.strerror}.{advice} Nothing changed."
                    ) from None
                regular = False
            if not regular or os.path.realpath(file) != str(file):
                raise ValueError(f"Expected a regular file in this checkout at {file}")
        check_helpers(helpers)
        current = workflow_version(source)
        if version is not None and current != version:
            raise ValueError(f"Incompatible workflow version in {source}. Use one complete release.")
        version = current
        sources.append(source)
    return sources


def links_made(made):
    """Describe how many links a stopped run made in each folder. The progress lines that listed
    them may not have reached anyone, so the error says how many remain."""
    if not made:
        return "No links were made."
    counts = ", ".join(f"{count} in {folder}" for folder, count in made.items())
    return f"Links made before this remain: {counts}."


def install(selected, destinations, dry_run=False):
    """Link the selected skills and their prerequisites into each destination folder.

    The whole request is checked before anything is written. Besides the checks on
    destinations and skills above, it is refused when an entry with a skill's name
    is anything but that skill's folder in this checkout, directly or through
    links, or when a folder to be written is not writable.
    """
    planned = checked_destinations(destinations)
    sources = checked_sources(selected)
    pending = []
    conflicts = []
    for destination in destinations:
        for source in sources:
            link = destination / source.name
            # A real folder matches the source only when it is the source itself, which happens
            # when the destination is, or links to, this checkout's skills folder.
            if os.path.isdir(link) and os.path.samefile(link, source):
                say("Already linked", link)
            elif os.path.islink(link):
                conflicts.append(f"{link}, which links to {os.readlink(link)}")
            elif os.path.lexists(link):
                # Through a linked skills folder, the entry may belong to another checkout.
                real = os.path.realpath(link)
                conflicts.append(str(link) if real == str(link) else f"{link}, which is {real}")
            else:
                pending.append((link, source))
    if conflicts:
        listed = "".join(f"  {conflict}\n" for conflict in conflicts)
        raise ValueError(
            f"Existing installation at:\n{listed}"
            "Nothing changed. Compare each entry with this checkout. To switch to this checkout, "
            "move the entry outside the skills folder. If the skills folder itself links into "
            "another checkout, remove only that link, using rm without -r or a trailing slash. Then retry."
        )
    for folder in dict.fromkeys(link.parent for link, _ in pending):
        nearest = next(path for path in (folder, *folder.parents) if os.path.exists(path))
        if not os.access(nearest, os.W_OK | os.X_OK):
            raise ValueError(f"Cannot create links in {folder} because {nearest} is not writable. Nothing changed.")

    if dry_run:
        for link, source in pending:
            say("Would link", f"{link} -> {source}")
        return
    made = Counter()  # The number of links made in each folder.
    for link, source in pending:
        now = Path(os.path.realpath(link.parent))
        if now != planned[link.parent]:
            # Letter case can hide from the checks above that one folder is inside another.
            raise ValueError(
                f"{link.parent} now leads to {now}, through a link added after the run began. "
                f"{links_made(made)} Choose separate folders, then rerun."
            )
        try:
            link.parent.mkdir(parents=True, exist_ok=True)
            # An exclusive create also protects a path added since the check above.
            link.symlink_to(source, target_is_directory=True)
        except OSError as exc:
            # Another spelling of a folder linked earlier in this run lands here.
            if (
                isinstance(exc, FileExistsError)
                and os.path.islink(link)
                and os.path.isdir(link)
                and os.path.samefile(link, source)
            ):
                say("Already linked", link)
                continue
            # Prerequisites are linked first, so earlier links stay usable and rerunning resumes.
            raise OSError(f"{exc}. {links_made(made)} Rerun after fixing this.") from exc
        made[link.parent] += 1
        say("Linked", f"{link} -> {source}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "skills", nargs="*", metavar="SKILL", help=f"Choose from {', '.join(REQUIRES)}. Omit to install all."
    )
    parser.add_argument(
        "--agent",
        action="append",
        default=[],
        choices=(*AGENTS, "all"),
        help="Also link into this agent's skills folder even if it was not detected: "
        "claude (~/.claude/skills), antigravity for the Antigravity IDE "
        "(~/.gemini/config/skills), or all for both. Repeatable.",
    )
    parser.add_argument(
        "--into",
        action="append",
        default=[],
        metavar="FOLDER",
        help="Also link into this skills folder, for any other agent. Repeatable.",
    )
    parser.add_argument(
        "--no-detect",
        action="store_true",
        help="Skip detected agent folders. Use only the shared folder and those named with --agent or --into.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Check and preview without writing.")
    args = parser.parse_args()
    # A folder name that is not valid text, possible on Linux, must not stop the run partway.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    requested = list(AGENTS) if "all" in args.agent else args.agent
    try:
        home = home_folder()
        found, unreadable = ([], {}) if args.no_detect else detect_agents(home, skip=requested)
        folders, aliases = skill_folders(home, [*found, *requested], args.into)
        notes = {
            home / AGENTS[name].folder: f" ({AGENTS[name].label} detected; skip with --no-detect)" for name in found
        }
        for folder in folders:
            say("Skills folder", f"{folder}{notes.get(folder, '')}")
        for alias, folder in aliases.items():
            say("Skills folder", f"{alias} (same as {folder})")
        for name, settings in unreadable.items():
            say(
                "Skipped folder",
                f"{home / AGENTS[name].folder} (cannot read {settings} or a folder "
                "above it; fix access, then rerun to include it)",
            )
        install(args.skills or REQUIRES, folders, args.dry_run)
    except (OSError, ValueError) as exc:
        print(f"Installation stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
