"""Final local deletion step only. See prune/SKILL.md for mandatory preconditions."""

import argparse
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path


def git(*args):
    return subprocess.run(["git", *args], stdout=subprocess.PIPE, check=True)


def direct(ref, oid):
    # Require exactly this direct branch. Include symref even for a same-ID alias.
    return git("for-each-ref", "--format=%(refname) %(objectname) %(symref)", ref).stdout == (
        f"{ref} {oid} \n".encode()
    )


def guard(ref, oid, phase):
    rows = sys.stdin.buffer.read().splitlines()
    if phase != "prepared":
        return 0
    # branch -d can supply zero for the old value. Read under Git's lock.
    if len(rows) != 1 or rows[0].split()[1:] != [b"0" * len(oid), ref.encode()]:
        return 1
    return 0 if direct(ref, oid) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    # Either way the checks below are the same. The flag records what the caller established.
    control = parser.add_mutually_exclusive_group(required=True)
    control.add_argument(
        "--exclusive",
        action="store_true",
        help="I verified prune eligibility and exclude competing use through deletion",
    )
    control.add_argument(
        "--accept-race",
        action="store_true",
        help="I verified prune eligibility, the user named this branch, nothing is using the"
        " repository, and I will report that a checkout could still race the deletion",
    )
    parser.add_argument("ref")
    parser.add_argument("oid")
    args = parser.parse_args()
    ref, oid = args.ref, args.oid
    git("check-ref-format", ref)
    if not ref.startswith("refs/heads/") or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", oid):
        parser.error("supply a full local branch ref and exact commit ID")
    if git("rev-parse", "--show-ref-format").stdout != b"files\n" or not direct(ref, oid):
        parser.error("unsupported backend or direct branch mismatch")
    bare = git("rev-parse", "--is-bare-repository").stdout == b"true\n"
    # Only a bare repository has a HEAD target that branch deletion could remove.
    if bare and git("symbolic-ref", "HEAD").stdout.rstrip(b"\n") == os.fsencode(ref):
        parser.error("preserve the bare repository HEAD target")
    # Add one invocation-scoped hook alongside all configured and native hooks.
    name = "prune" + uuid.uuid4().hex
    command = shlex.join([sys.executable, str(Path(__file__).resolve()), "--guard", ref, oid])
    config = ["-c", f"hook.{name}.event=reference-transaction", "-c", f"hook.{name}.command={command}"]
    if name.encode() not in git(*config, "hook", "list", "reference-transaction").stdout.splitlines():
        parser.error("Git cannot register the transaction guard")
    git(*config, "branch", "-d", "--", ref[len("refs/heads/") :])
    # Git reports even expected absence on stderr. Keep all other diagnostics.
    result = subprocess.run(
        ["git", "show-ref", "--exists", ref], stderr=subprocess.PIPE, env=dict(os.environ, LC_ALL="C"), check=False
    )
    diagnostics = result.stderr.splitlines(keepends=True)
    if result.returncode == 2 and b"error: reference does not exist\n" in diagnostics:
        diagnostics.remove(b"error: reference does not exist\n")
    sys.stderr.buffer.writelines(diagnostics)
    if result.returncode != 2:
        sys.exit("absence unverified, reconcile before proceeding")
    # A checkout that raced the deletion is now on a missing branch.
    if b"branch " + os.fsencode(ref) in git("worktree", "list", "--porcelain").stdout.splitlines():
        sys.exit(f"a checkout moved to {ref} during deletion, restore it now: git branch NAME {oid}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--guard"]:
        sys.exit(guard(*sys.argv[2:]))
    main()
