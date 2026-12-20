"""Check commit messages and pull request titles against Conventional Commits.

The rules are in CONTRIBUTING.md. Uses only the standard library.

    python3 scripts/check_commits.py --range origin/main..HEAD   # every commit in a range
    python3 scripts/check_commits.py --title "docs: fix a link"  # a pull request title
    python3 scripts/check_commits.py --message-file FILE         # a commit-msg hook
"""

import argparse
import re
import subprocess
import sys

TYPES = ("feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert")
MAX_HEADER = 72
HEADER = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^()]*)\))?(?P<breaking>!)?: (?P<description>.*)$")
SCOPE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# Prefixes that git rebase --autosquash folds away. They are fine locally but must not land.
AUTOSQUASH = ("fixup! ", "squash! ", "amend! ")
# The messages git itself writes for a merge. The hook lets these through; CI skips merge commits.
GIT_MERGE = re.compile(r"^Merge (branch|remote-tracking branch|tag|commit|pull request) ")


def header_errors(header):
    """Return the problems with one header line, or an empty list."""
    match = HEADER.match(header)
    if not match:
        return ['must look like "type(scope): description" or "type: description"']
    errors = []
    kind, scope, description = match.group("type", "scope", "description")
    if kind not in TYPES:
        errors.append(f'unknown type "{kind}"; use one of: {", ".join(TYPES)}')
    if scope is not None and not SCOPE.match(scope):
        errors.append(f'scope "{scope}" must be lowercase letters, digits and hyphens')
    if not description.strip():
        errors.append("description is empty")
    elif description != description.strip():
        errors.append("description has extra spaces")
    elif description.endswith("."):
        errors.append("description ends with a period")
    if len(header) > MAX_HEADER:
        errors.append(f"header is {len(header)} characters; keep it to {MAX_HEADER}")
    return errors


def strip_comments(message):
    """Drop lines starting with # and everything below a scissors line, as git's default cleanup does.

    Assumes git's default comment character. CI checks the stored message, so a local miss here is caught there.
    """
    lines = []
    for line in message.splitlines():
        if line.startswith("# ------------------------ >8 ------------------------"):
            break
        if not line.startswith("#"):
            lines.append(line.rstrip())
    return "\n".join(lines).strip("\n")


def message_errors(message, allow_autosquash=False):
    """Return the problems with a full commit message, or an empty list."""
    lines = message.splitlines()
    if not lines or not lines[0].strip():
        return ["message is empty"]
    header = lines[0]
    if allow_autosquash and header.startswith(AUTOSQUASH):
        return []
    if header.startswith(AUTOSQUASH):
        return ["squash fixup!, squash! and amend! commits into the commits they fix before merging"]
    errors = header_errors(header)
    if len(lines) > 1 and lines[1].strip():
        errors.append("leave a blank line between the header and the body")
    return errors


class GitError(Exception):
    pass


def git(*args):
    result = subprocess.run(
        ["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    if result.returncode:
        raise GitError(result.stderr.strip() or f"git {' '.join(args)} exited with {result.returncode}")
    return result.stdout


def merging():
    """Return whether a merge is in progress in the current repository."""
    try:
        git("rev-parse", "-q", "--verify", "MERGE_HEAD")
    except GitError:
        return False
    return True


def check_range(revision_range):
    """Check every non-merge commit in a range and return (failures, number of commits checked).

    Merge commits are skipped: GitHub writes the message of the merge that lands a pull request.
    """
    failures = []
    shas = git("rev-list", "--no-merges", "--reverse", revision_range).split()
    for sha in shas:
        message = git("log", "-1", "--format=%B", sha).strip("\n")
        errors = message_errors(message)
        if errors:
            failures.append((f"{sha[:7]} {message.splitlines()[0] if message else ''}", errors))
    return failures, len(shas)


def report(failures):
    for subject, errors in failures:
        print(f"Not a conventional commit: {subject}", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
    if failures:
        print("See the commit message rules in CONTRIBUTING.md.", file=sys.stderr)
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--range", help="check each non-merge commit in a git revision range")
    group.add_argument("--title", help="check a pull request title")
    group.add_argument("--message-file", help="check a commit message file, as a commit-msg hook")
    args = parser.parse_args(argv)

    if args.range is not None:
        if not args.range.strip():
            print("--range is empty", file=sys.stderr)
            return 2
        try:
            failures, count = check_range(args.range)
        except GitError as error:
            print(f"Could not list the commits in {args.range}: {error}", file=sys.stderr)
            return 2
        print(f"Checked {count} commit{'' if count == 1 else 's'} in {args.range}.", file=sys.stderr)
        return report(failures)
    if args.title is not None:
        errors = header_errors(args.title) if args.title.strip() else ["title is empty"]
        return report([(args.title, errors)] if errors else [])
    with open(args.message_file, encoding="utf-8", errors="replace") as handle:
        message = strip_comments(handle.read())
    # git's own message for a merge in progress, and fixups made during local work, pass the hook.
    if GIT_MERGE.match(message) and merging():
        return 0
    errors = message_errors(message, allow_autosquash=True)
    return report([(message.splitlines()[0] if message else "", errors)] if errors else [])


if __name__ == "__main__":
    sys.exit(main())
