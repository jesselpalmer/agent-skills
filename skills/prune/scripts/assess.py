"""Report what Git shows about possible removals, without changing anything. See prune/SKILL.md.

    python3 assess.py --target refs/remotes/origin/main --branch refs/heads/topic --worktree ../topic

The answer covers local Git facts only. "clear" means none of them forbids removal. It is not
permission, and `still_to_check` lists what Git can't show. "keep" always comes with reasons.
All candidates are judged together, so one never counts as another's only backup.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

WORKFLOW_VERSION = "3"
STILL_TO_CHECK = [
    "that the person owns each resource and its work is finished",
    "open pull requests, stacks, queues, agents and automation that use it",
    "the live state on the host, because remote-tracking refs can be old",
    "retention rules, protected names and other effects of deletion",
    "everything here again, right before removal",
]
ONGOING = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply", "sequencer")


class GitError(Exception):
    pass


def git(*args, cwd=".", check=True, codes=(0,)):
    """Run a read-only Git command without hooks, helpers, lazy fetches or index refreshes."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args]
    done = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, errors="surrogateescape", check=False
    )
    if check and done.returncode not in codes:
        raise GitError(f"git {args[0]}: {' '.join(done.stderr.split())[:200]}")
    return done.stdout if done.returncode in codes else None


def commit(name, cwd="."):
    found = git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}", cwd=cwd, check=False)
    return found.strip() if found else None


def listed_worktrees():
    found = []
    # -z keeps unusual paths exact.
    for block in git("worktree", "list", "--porcelain", "-z").split("\0\0"):
        entry = {line.split(" ", 1)[0]: line.partition(" ")[2] for line in block.split("\0") if line}
        if entry:
            found.append(entry)
    return found


def contains(target, oid):
    return git("merge-base", "--is-ancestor", oid, target, check=False) is not None


def reflog(folder, name):
    """Commit IDs in a reflog, old and new, read from the file so nothing expires or is skipped."""
    path = Path(folder, "logs", name)
    if not path.exists():
        return None
    found = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        found.update(part for part in line.split(" ", 2)[:2] if part.strip("0"))
    return found


class Repository:
    def __init__(self, target, removing):
        self.common = git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        self.target = commit(target)
        if not self.target:
            raise GitError(f"the target {target} is not a commit here")
        self.target_ref = (git("rev-parse", "--symbolic-full-name", target, check=False) or "").strip()
        self.worktrees = listed_worktrees()
        self.refs = {}
        for line in git("for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)").splitlines():
            name, oid, symbolic = line.split("\0")
            self.refs[name] = (oid, symbolic)
        # Refs that will still be there afterwards. A detached HEAD or a reflog is no lasting backup.
        self.survivors = [name for name in self.refs if name not in removing]
        self.gaps = []
        if git("rev-parse", "--is-shallow-repository").strip() == "true":
            self.gaps.append("the history is shallow, so a missing ancestor proves nothing")
        if Path(self.common, "info", "grafts").exists():
            self.gaps.append("the repository has grafts, which change what counts as an ancestor")
        # A Git without this option repeats it back. Such a Git has only the files format.
        if git("rev-parse", "--show-ref-format", check=False) not in ("files\n", "--show-ref-format\n", None):
            self.gaps.append("the ref storage isn't the files format, so reflogs could not be read")
        self.defaults = {symbolic for name, (_, symbolic) in self.refs.items() if name.endswith("/HEAD") and symbolic}

    def only_copies(self, oids):
        """The commits that no surviving ref reaches, or None when that can't be told."""
        lost = []
        for oid in sorted(oids):
            if commit(oid) is None:
                # Already collected. There is nothing left to lose, and nothing to prove either.
                continue
            holders = git("for-each-ref", "--contains", oid, "--format=%(refname)", check=False)
            if holders is None:
                return None
            if not set(holders.split()) & set(self.survivors):
                lost.append(oid)
        return lost


def judge_history(repo, oids, what, reasons, unknown):
    if oids is None:
        unknown.append(f"{what} has no reflog here, so past work can't be ruled out")
        return
    lost = repo.only_copies(oids)
    if lost is None:
        unknown.append(f"the history in {what} could not be traced")
    elif lost:
        reasons.append(f"{what} is the last trace of {len(lost)} commits: {', '.join(oid[:12] for oid in lost[:5])}")


def judge_branch(repo, ref, removing_paths):
    reasons, unknown = [], []
    if not ref.startswith("refs/heads/"):
        return {"kind": "branch", "name": ref, "verdict": "keep", "reasons": ["give a full local ref, refs/heads/..."]}
    if ref not in repo.refs:
        return {"kind": "branch", "name": ref, "verdict": "absent", "reasons": [], "unknown": []}
    oid, symbolic = repo.refs[ref]
    if symbolic:
        reasons.append(f"it is a symbolic ref to {symbolic}")
    pointing = [name for name, (_, to) in repo.refs.items() if to == ref]
    if pointing:
        reasons.append(f"{', '.join(pointing)} points to it")
    if ref == repo.target_ref:
        reasons.append("it is the target")
    short = ref[len("refs/heads/") :]
    if any(name.endswith(f"/{short}") and name.startswith("refs/remotes/") for name in repo.defaults):
        reasons.append("it is a default branch")
    for entry in repo.worktrees:
        if entry.get("branch") == ref and os.path.realpath(entry["worktree"]) not in removing_paths:
            reasons.append(f"it is checked out in {entry['worktree']}")
        elif entry.get("branch") == ref:
            unknown.append(f"it can go only after the worktree {entry['worktree']}")
    if (git("symbolic-ref", "--quiet", "HEAD", cwd=repo.common, check=False) or "").strip() == ref:
        reasons.append("it is the primary checkout's or bare repository's HEAD")
    if not contains(repo.target, oid):
        reasons.append(f"its tip {oid[:12]} is not in the target. A squash or rebase merge needs the host's record")
    judge_history(repo, reflog(repo.common, ref), "its reflog", reasons, unknown)
    return finish("branch", ref, oid, reasons, [*unknown, *repo.gaps])


def judge_worktree(repo, path):
    real = os.path.realpath(path)
    reasons, unknown = [], []
    entry = next((item for item in repo.worktrees if os.path.realpath(item["worktree"]) == real), None)
    if entry is None:
        return {
            "kind": "worktree",
            "name": path,
            "verdict": "keep",
            "reasons": ["Git has no worktree registered there"],
        }
    head = entry.get("HEAD", "")
    if os.path.islink(path):
        reasons.append("the path is a link")
    if entry is repo.worktrees[0]:
        reasons.append("it is the primary checkout or the bare repository")
    here = os.path.realpath(os.getcwd())
    if here == real or here.startswith(real + os.sep):
        reasons.append("it is the current checkout")
    if "locked" in entry:
        reasons.append("it is locked")
    if not os.path.isdir(real):
        reasons.append("its folder is missing or can't be reached")
        return finish("worktree", real, head, reasons, repo.gaps)
    folder = git("rev-parse", "--absolute-git-dir", cwd=real).strip()
    if "detached" in entry:
        reasons.append("its HEAD is detached")
    busy = [name for name in ONGOING if Path(folder, name).exists()]
    if busy:
        reasons.append(f"an operation is unfinished: {', '.join(busy)}")
    if not head.strip("0"):
        reasons.append("it has no commit yet")
    elif not contains(repo.target, head):
        reasons.append(f"its commit {head[:12]} is not in the target")
    # `git status` runs clean filters, which are programs the repository's settings name.
    # Those in the person's own or the system's settings, such as Git LFS, are theirs to trust.
    filters = git("config", "--show-scope", "--get-regexp", r"^filter\..*\.(clean|process)$", cwd=real, check=False)
    if any(line.split("\t")[0] not in ("system", "global") for line in (filters or "").splitlines()):
        reasons.append("the repository sets its own Git filters, so its files were not compared")
    else:
        judge_files(real, reasons)
    judge_history(repo, reflog(folder, "HEAD"), "its HEAD reflog", reasons, unknown)
    private = [name for name in ("refs/bisect", "refs/worktree", "refs/rewritten") if Path(folder, name).exists()]
    if private:
        reasons.append(f"it has refs of its own: {', '.join(private)}")
    return finish("worktree", real, head, reasons, [*unknown, *repo.gaps])


def judge_files(path, reasons):
    """Count, but never name, files that removal would lose."""
    counts = {"changed": 0, "untracked": 0, "ignored": 0}
    status = git("status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching", cwd=path)
    fields = iter(status.split("\0"))
    for field in fields:
        if not field:
            continue
        code = field[:2]
        counts["untracked" if code == "??" else "ignored" if code == "!!" else "changed"] += 1
        if "R" in code or "C" in code:
            next(fields, None)  # The old name of a rename follows as its own field.
    reasons += [f"{count} {kind} paths" for kind, count in counts.items() if count]
    flagged = [line for line in git("ls-files", "-v", "-z", cwd=path).split("\0") if re.match(r"[a-zS] ", line)]
    if flagged:
        reasons.append(f"{len(flagged)} files have edits hidden from status by skip-worktree or assume-unchanged")
    if any(line.startswith("160000 ") for line in git("ls-files", "-s", "-z", cwd=path).split("\0")):
        reasons.append("it has submodules")
    for folder, names, files in os.walk(path):
        if folder != path and (".git" in names or ".git" in files):
            reasons.append("it holds another repository")
            break


def finish(kind, name, oid, reasons, unknown):
    verdict = "keep" if reasons else "unknown" if unknown and not only_order(unknown) else "clear"
    return {"kind": kind, "name": name, "oid": oid, "verdict": verdict, "reasons": reasons, "unknown": unknown}


def only_order(unknown):
    return all(text.startswith("it can go only after") for text in unknown)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", required=True, help="where the work should have landed, as a ref or commit")
    parser.add_argument("--branch", action="append", default=[], help="a full local ref, repeatable")
    parser.add_argument("--worktree", action="append", default=[], help="a linked worktree's path, repeatable")
    args = parser.parse_args(argv)
    if not args.branch and not args.worktree:
        parser.error("name at least one --branch or --worktree")
    try:
        repo = Repository(args.target, set(args.branch))
        rows = [judge_worktree(repo, path) for path in args.worktree]
        # A worktree that has to stay keeps its branch in use.
        leaving = {row["name"] for row in rows if row["verdict"] == "clear"}
        rows += [judge_branch(repo, ref, leaving) for ref in args.branch]
    except (GitError, OSError) as error:
        print(json.dumps({"error": str(error)}))
        return 3
    result = {
        "workflow_version": WORKFLOW_VERSION,
        "repository": repo.common,
        "target": {"ref": repo.target_ref, "oid": repo.target},
        "candidates": rows,
        "still_to_check": STILL_TO_CHECK,
    }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
