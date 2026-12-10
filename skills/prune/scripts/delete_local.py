"""Final local deletion step only. See prune/SKILL.md for mandatory preconditions."""

import argparse
from pathlib import Path
import re
import shlex
import subprocess
import sys
import uuid


def git(*args, check=True):
    return subprocess.run(["git", *args], stdout=subprocess.PIPE, check=check)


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
    parser.add_argument("--exclusive", required=True, action="store_true",
                        help="I verified prune eligibility and exclude competing use through deletion")
    parser.add_argument("ref")
    parser.add_argument("oid")
    args = parser.parse_args()
    ref, oid = args.ref, args.oid
    git("check-ref-format", ref)
    if not ref.startswith("refs/heads/") or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", oid):
        parser.error("supply a full local branch ref and exact commit ID")
    if git("rev-parse", "--show-ref-format").stdout != b"files\n" or not direct(ref, oid):
        parser.error("unsupported backend or direct branch mismatch")
    # Add one invocation-scoped hook alongside all configured and native hooks.
    name = "prune" + uuid.uuid4().hex
    command = shlex.join([sys.executable, str(Path(__file__).resolve()), "--guard", ref, oid])
    config = ["-c", f"hook.{name}.event=reference-transaction",
              "-c", f"hook.{name}.command={command}"]
    if name.encode() not in git(*config, "hook", "list", "reference-transaction").stdout.splitlines():
        parser.error("Git cannot register the transaction guard")
    git(*config, "branch", "-d", "--", ref[len("refs/heads/"):])
    if git("show-ref", "--exists", ref, check=False).returncode != 2:
        sys.exit("absence unverified, reconcile before proceeding")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--guard"]:
        sys.exit(guard(*sys.argv[2:]))
    main()
