"""The skills an agent gets in each condition of an experiment.

- `plain`: no Codepail skill at all.
- `current`: the skills at PINNED, the revision this harness was written against.
- `rev:<revision>`: the skills at any other commit in this repository.
- `worktree`: the skills in this checkout, with uncommitted changes.
- `variant:<name>`: this checkout's skills with one experimental change from evals/variants.
- `handoff:fresh` and `handoff:reuse`: this checkout's skills, for the case in which the runner hands
  a verified finding to a new agent or back to the one that wrote the work.

Each condition is written out as a folder of skills and identified by the digest of every skill
in it, so a report can say exactly which folders two conditions differ in.

    python3 evals/conditions.py list
    python3 evals/conditions.py build variant:coordinate-reuse --out /tmp/skills
"""

import argparse
import io
import os
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness
import sandbox
from taskkit import folder_digest

PINNED = "083ab781dfb68a75dbaa2ad2986030b492aa8fab"
VARIANTS = Path(__file__).resolve().parent / "variants"


# For the case that the runner itself conducts. The skills are the same in both.
HANDOFFS = {
    "handoff:fresh": "Once a reviewer's finding is verified, a new agent makes the repair.",
    "handoff:reuse": "Once a reviewer's finding is verified, the agent that wrote the candidate makes the repair.",
}


class ConditionError(ValueError):
    """A condition that can't be built, such as a variant whose source text has changed."""


class Replace(NamedTuple):
    """Swap one passage of a skill. The old text has to appear exactly once."""

    file: str
    old: str
    new: str


class Move(NamedTuple):
    """Move the passage from `start` up to `end` into a file of its own and leave a pointer."""

    file: str
    start: str
    end: str
    to: str
    title: str
    pointer: str


class Variant(NamedTuple):
    name: str
    skill: str
    why: str
    edits: tuple


def load_variant(name):
    path = VARIANTS / f"{name}.py"
    if not re.fullmatch(r"[a-z0-9-]+", name) or not path.is_file():
        raise ConditionError(f"there is no variant {name!r}. Choose from {', '.join(variant_names()) or 'none'}")
    values = runpy.run_path(str(path), init_globals={"Replace": Replace, "Move": Move})
    return Variant(name, values["SKILL"], values["WHY"], tuple(values["EDITS"]))


def variant_names():
    return sorted(path.stem for path in VARIANTS.glob("*.py"))


def once(text, passage, file):
    if text.count(passage) != 1:
        raise ConditionError(f"{file}: expected exactly one match for {passage[:70]!r}, found {text.count(passage)}")
    return text.index(passage)


def apply_variant(variant, folder):
    """Derive the variant from the maintained skills, so there is only one source to keep up."""
    for edit in variant.edits:
        path = folder / edit.file
        text = path.read_text(encoding="utf-8")
        if isinstance(edit, Replace):
            once(text, edit.old, edit.file)
            path.write_text(text.replace(edit.old, edit.new), encoding="utf-8")
            continue
        start, end = once(text, edit.start, edit.file), once(text, edit.end, edit.file)
        if end <= start:
            raise ConditionError(f"{edit.file}: the passage to move ends before it starts")
        target = folder / edit.to
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise ConditionError(f"{edit.to} already exists")
        target.write_text(f"# {edit.title}\n\n{text[start:end].strip()}\n", encoding="utf-8")
        path.write_text(text[:start] + edit.pointer.strip() + "\n\n" + text[end:], encoding="utf-8")


def git_env():
    """Reading this checkout needs no key and none of the user's Git settings."""
    return {**sandbox.clean_env(), "HOME": os.environ.get("HOME", "/")}


def resolve(revision):
    """The full commit id of a revision, or ConditionError with what to do about it."""
    command = ["git", "rev-parse", "--verify", "-q", "--end-of-options", f"{revision}^{{commit}}"]
    done = subprocess.run(command, cwd=harness.ROOT, env=git_env(), capture_output=True, text=True, check=False)
    if done.returncode:
        raise ConditionError(f"this checkout has no commit {revision}. In a shallow clone, run git fetch --unshallow.")
    return done.stdout.strip()


def extract(revision, folder):
    command = ["git", "archive", "--format=tar", resolve(revision), "skills"]
    done = subprocess.run(command, cwd=harness.ROOT, env=git_env(), capture_output=True, check=False)
    if done.returncode:
        raise ConditionError(f"can't read the skills at {revision}: {done.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as archive:
        for member in archive:
            if member.isfile():
                target = folder / Path(member.name).relative_to("skills")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.extractfile(member).read())
                target.chmod(member.mode & 0o755)


def build(condition, folder):
    """Write a condition's skills into an empty folder and return what they are."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    revision, why = None, ""
    if condition == "plain":
        pass
    elif condition in HANDOFFS:
        # Both use this checkout's skills unchanged. They differ only in who gets the repair.
        for name in harness.SKILL_NAMES:
            shutil.copytree(harness.SKILLS / name, folder / name, ignore=shutil.ignore_patterns(*harness.CLUTTER))
        why = HANDOFFS[condition]
    elif condition == "current" or condition.startswith("rev:"):
        revision = resolve(PINNED if condition == "current" else condition[4:])
        extract(revision, folder)
    elif condition == "worktree" or condition.startswith("variant:"):
        for name in harness.SKILL_NAMES:
            shutil.copytree(harness.SKILLS / name, folder / name, ignore=shutil.ignore_patterns(*harness.CLUTTER))
        if condition != "worktree":
            variant = load_variant(condition[len("variant:") :])
            why = variant.why
            apply_variant(variant, folder)
    else:
        raise ConditionError(
            f"unknown condition {condition!r}. Use plain, current, rev:<commit>, worktree, variant:<name>, "
            "handoff:fresh or handoff:reuse."
        )
    digests = {path.name: folder_digest(path) for path in sorted(folder.iterdir()) if (path / "SKILL.md").is_file()}
    made = {"name": condition, "revision": revision, "why": why, "skills": digests}
    return {**made, "handoff": condition.partition(":")[2]} if condition in HANDOFFS else made


def names_in(folder):
    """The skills that a folder holds."""
    return {path.parent.name for path in Path(folder).glob("*/SKILL.md")}


def required(skill):
    """A skill and every sibling it needs, from the installer's own list. A case without a skill needs none."""
    if skill is None:
        return []
    sys.path.insert(0, str(harness.ROOT))
    import install

    return install.installation_order([skill])


def material(folder, skill):
    """How much text one skill's folder holds: loaded at once, and loaded only on request.

    Words are counted, not tokens, because counting tokens needs a provider's tokenizer.
    """
    words = {}
    for path in sorted((Path(folder) / skill).rglob("*.md")):
        words[path.relative_to(Path(folder) / skill).as_posix()] = len(path.read_text(encoding="utf-8").split())
    first = words.pop("SKILL.md", 0)
    return {"SKILL.md": first, "on request": words, "total": first + sum(words.values())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show the variants and how each one changes the amount of text")
    make = commands.add_parser("build", help="write a condition's skills to a new folder")
    make.add_argument("condition")
    make.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            if args.out.exists() and any(args.out.iterdir()):
                parser.error(f"{args.out} is not empty")
            built = build(args.condition, args.out)
            print(f"Wrote {len(built['skills'])} skills to {args.out}. {built['why']}".strip())
            return 0
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            build("worktree", Path(tmp) / "worktree")
            for name in variant_names():
                variant = load_variant(name)
                build(f"variant:{name}", Path(tmp) / name)
                was = material(Path(tmp) / "worktree", variant.skill)
                now = material(Path(tmp) / name, variant.skill)
                print(f"variant:{name}\n  {variant.why}")
                print(f"  SKILL.md: {was['SKILL.md']} words by default, {now['SKILL.md']} here")
                for file, words in now["on request"].items():
                    print(f"  {file}: {words} words, read only when needed")
                print(f"  everything loaded: {was['total']} words by default, {now['total']} here")
    except ConditionError as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
