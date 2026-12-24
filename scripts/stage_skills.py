#!/usr/bin/env python3
"""Copy skills from one commit into another repository's .claude/skills, for cloud sessions there.

Use it only where the codepail plugin can't be added to a Claude account. With both, every skill shows twice.
It previews by default and changes nothing until --apply. A manifest beside the skills records the commit and
the digest of every copied file, so a later run refreshes or removes only files it wrote that nobody changed.

    python3 scripts/stage_skills.py ../my-app                      # preview every skill
    python3 scripts/stage_skills.py ../my-app coverage --apply     # coverage and what it depends on
    python3 scripts/stage_skills.py ../my-app --apply              # refresh to this checkout's commit
    python3 scripts/stage_skills.py ../my-app --remove --apply     # take the copies out again

It never commits. Review the files in the other repository, then commit them there yourself.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install

MANIFEST = ".codepail.json"
SIBLING = re.compile(r"\.\./([a-z][a-z-]*)/")


class StageError(ValueError):
    pass


def git(*args):
    done = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=False)
    if done.returncode:
        raise StageError(f"git {args[0]}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_skills(revision, names):
    """{path below .claude/skills: (content, executable)} for these skills at a commit."""
    files = {}
    for line in git("ls-tree", "-rz", revision, "--", "skills/").split(b"\0"):
        if not line:
            continue
        meta, _, path = line.decode().partition("\t")
        mode, kind, blob = meta.split()
        name = path.removeprefix("skills/")
        if name.split("/")[0] not in names:
            continue
        if kind != "blob" or mode == "120000":
            raise StageError(f"{path} is a link, and only plain files can be copied")
        files[name] = (git("cat-file", "blob", blob), mode == "100755")
    missing = [name for name in names if f"{name}/SKILL.md" not in files]
    # A skill that says to read ../panel/SKILL.md needs that folder beside it, whatever the installer's list says.
    for path, (data, _) in files.items():
        if path.endswith(".md"):
            missing += [
                name for name in SIBLING.findall(data.decode()) if name in install.REQUIRES and name not in names
            ]
    if missing:
        raise StageError(f"{revision[:12]} needs {', '.join(sorted(set(missing)))}, which the selection doesn't hold")
    return files


def target_folder(project):
    """The project's skills folder. A link on the way could lead the copies into somebody's own skills."""
    project = Path(project).resolve()
    if not (project / ".git").exists():
        raise StageError(f"{project} is not the top folder of a Git repository")
    if project == ROOT:
        raise StageError("that is Codepail itself")
    target = project / ".claude" / "skills"
    for folder in (target.parent, target):
        if folder.is_symlink() or folder.exists() and not folder.is_dir():
            raise StageError(f"{folder} is a link or a file, so nothing is copied into it")
    return target


def read_manifest(target):
    path = target / MANIFEST
    if not path.exists() and not path.is_symlink():
        return {}
    try:
        if path.is_symlink():
            raise ValueError("it is a link")
        owned = json.loads(path.read_text(encoding="utf-8"))["files"]
        for name, value in owned.items():
            if not re.fullmatch(r"[\w-]+(/[\w.-]+)+", name) or ".." in name.split("/") or not isinstance(value, str):
                raise ValueError(f"it lists {name!r}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise StageError(f"{path} can't be used: {error}") from None
    return owned


def state(target, name):
    """The digest of a file in the skills folder, None when nothing is there, or "other" for a link or folder."""
    path = target / name
    if any(part.is_symlink() for part in (path, *path.parents) if target in part.parents):
        return "other"
    if not path.exists():
        return None
    return digest(path.read_bytes()) if path.is_file() else "other"


def plan(target, owned, wanted):
    """(what to do with each file, the problems that stop all of it)."""
    steps, problems = {"add": [], "update": [], "remove": []}, []
    for name in sorted({name.split("/")[0] for name in wanted}):
        folder = target / name
        if (folder.exists() or folder.is_symlink()) and not any(path.startswith(f"{name}/") for path in owned):
            problems.append(f"{name}/ is already there and isn't one of these copies")
    strangers = {problem.split("/")[0] for problem in problems}
    for name in sorted({*wanted, *owned}):
        if name.split("/")[0] in strangers:
            continue
        now = state(target, name)
        if now is not None and now != owned.get(name):
            problems.append(f"{name} was changed or added here")
        elif name not in wanted:
            steps["remove"] += [name] if now else []
        elif now is None:
            steps["add"].append(name)
        elif now != digest(wanted[name][0]):
            steps["update"].append(name)
    return steps, problems


def carry_out(target, steps, wanted):
    for name in (*steps["add"], *steps["update"]):
        data, executable = wanted[name]
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o755 if executable else 0o644)
    for name in steps["remove"]:
        path = target / name
        path.unlink()
        for folder in path.parents:
            if folder == target or any(folder.iterdir()):
                break
            folder.rmdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", help="the top folder of the repository to copy into")
    parser.add_argument("skill", nargs="*", help="skills to copy, with what they depend on (default: every skill)")
    parser.add_argument("--revision", default="HEAD", help="the Codepail commit to copy from (default: HEAD)")
    parser.add_argument("--remove", action="store_true", help="remove the copies instead")
    parser.add_argument("--apply", action="store_true", help="make the changes that the preview shows")
    args = parser.parse_args(argv)
    if args.remove and args.skill:
        parser.error("--remove takes every copy out, so name no skill")
    try:
        unknown = sorted(set(args.skill) - set(install.REQUIRES))
        if unknown:
            raise StageError(f"no skill named {', '.join(unknown)}")
        target = target_folder(args.project)
        owned = read_manifest(target)
        if args.remove and not owned:
            print(f"No copies from here are in {target}.")
            return 0
        revision = git("rev-parse", "--verify", "--end-of-options", f"{args.revision}^{{commit}}").decode().strip()
        names = install.installation_order(args.skill or list(install.REQUIRES))
        wanted = {} if args.remove else read_skills(revision, names)
        steps, problems = plan(target, owned, wanted)
        if problems:
            raise StageError("nothing was changed:\n  " + "\n  ".join(problems))
    except StageError as error:
        print(f"stage_skills.py: {error}", file=sys.stderr)
        return 1
    print(f"{target}, {'removing the copies' if args.remove else f'from Codepail {revision[:12]}'}:")
    for step, files in steps.items():
        for name in files:
            print(f"  {step:<7}{name}")
    if not any(steps.values()):
        print("  every file is up to date")
    if not args.apply:
        print("Preview only. Add --apply to make these changes.")
        return 0
    carry_out(target, steps, wanted)
    if args.remove:
        (target / MANIFEST).unlink()
        print("Removed. Review and commit the change in that repository.")
        return 0
    kept = {"source": "https://github.com/jesselpalmer/codepail", "revision": revision}
    kept["files"] = {name: digest(data) for name, (data, _) in sorted(wanted.items())}
    target.mkdir(parents=True, exist_ok=True)
    (target / MANIFEST).write_text(json.dumps(kept, indent=2) + "\n", encoding="utf-8")
    print("Done. Review and commit the change in that repository, then start a new cloud session there.")
    print("Don't also enable the codepail plugin for those sessions, or each skill shows twice.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
