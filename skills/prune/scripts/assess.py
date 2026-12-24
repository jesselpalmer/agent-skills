"""Report what Git shows about possible removals, without changing anything. See prune/SKILL.md.

    python3 assess.py --target refs/remotes/origin/main --branch refs/heads/topic --worktree ../topic

The answer covers local Git facts only. "clear" means none of them forbids removal. It is not
permission, and `still_to_check` lists what Git can't show. "keep" always comes with reasons.
"needs-proof" means only that Git alone can't settle it, as after a squash merge or for a detached
checkout. Name every ref that is also going away, including remote ones, with --also-removing.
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
    "files or jobs that read, by ID, a commit no branch or tag would hold afterward",
    "retention rules, protected names and other effects of deletion",
    "everything here again, right before removal",
]
ONGOING = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply", "sequencer")

PASSING = ("refs/stash", "refs/bisect/", "refs/worktree/", "refs/rewritten/")
COPIED = ("refs/remotes/", "refs/prefetch/")


class GitError(Exception):
    pass


def git(*args, cwd=".", check=True, codes=(0,), warnings=None):
    """Run a read-only Git command without hooks, helpers, lazy fetches or index refreshes."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args]
    done = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, errors="surrogateescape", check=False
    )
    if check and done.returncode not in codes:
        raise GitError(f"git {args[0]}: {' '.join(done.stderr.split())[:200]}")
    if warnings is not None and done.stderr.strip():
        warnings.append(" ".join(done.stderr.split())[:200])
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


def pseudo_refs(folder):
    """Commit IDs in a checkout's own FETCH_HEAD, ORIG_HEAD and the like.

    An ordinary fetch lists every remote branch as not-for-merge. Those are the remote's work, not this checkout's.
    """
    found = set()
    for path in Path(folder).glob("*_HEAD"):
        if path.is_file():
            words = (line.split() for line in path.read_text(encoding="utf-8", errors="replace").splitlines())
            words = (line for line in words if "not-for-merge" not in line[1:2])
            found.update(line[0] for line in words if line and re.fullmatch(r"[0-9a-f]{40,64}", line[0]))
    return found


def branches_in_progress(common):
    """Branches that a bisect or rebase will return to. `git worktree list` shows those as detached."""
    found = {}
    for folder in [Path(common), *Path(common, "worktrees").glob("*")]:
        for name in ("BISECT_START", "rebase-merge/head-name", "rebase-apply/head-name"):
            path = folder / name
            if path.is_file():
                branch = path.read_text(encoding="utf-8", errors="replace").strip()
                ref = branch if branch.startswith("refs/") else f"refs/heads/{branch}"
                found[ref] = f"{name.split('/')[0]} in {folder}"
        # A rebase with --update-refs moves these at its end.
        path = folder / "rebase-merge/update-refs"
        if path.is_file():
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            found.update({line: f"rebase-merge in {folder}" for line in lines if line.startswith("refs/")})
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
        # Refs that will still be there afterwards. A detached HEAD or a reflog is no lasting backup, and
        # neither is a symbolic ref or one that ends with the operation it belongs to.
        self.survivors = {
            name
            for name, (_, symbolic) in self.refs.items()
            if name not in removing and not symbolic and not name.startswith(PASSING)
        }
        # A copy of a remote ref can vanish at the next fetch, so on its own it proves little.
        self.lasting = {
            name for name in self.survivors if not name.startswith(COPIED) or name in (self.target_ref, target)
        }
        self.in_progress = branches_in_progress(self.common)
        self.gaps = []
        if git("rev-parse", "--is-shallow-repository").strip() == "true":
            self.gaps.append("the history is shallow, so a missing ancestor proves nothing")
        if Path(self.common, "info", "grafts").exists():
            self.gaps.append("the repository has grafts, which change what counts as an ancestor")
        # A Git without this option repeats it back. Such a Git has only the files format.
        if git("rev-parse", "--show-ref-format", check=False) not in ("files\n", "--show-ref-format\n", None):
            self.gaps.append("the ref storage isn't the files format, so reflogs could not be read")
        self.defaults = {symbolic for name, (_, symbolic) in self.refs.items() if name.endswith("/HEAD") and symbolic}

    def holders(self, oid):
        """The refs that reach a commit and will stay, or None when that can't be told."""
        found = git("for-each-ref", "--contains", oid, "--format=%(refname)", check=False)
        return None if found is None else set(found.split()) & self.survivors


class Findings:
    """What stands against removing one candidate."""

    def __init__(self):
        self.reasons, self.proof, self.unknown = [], [], []

    def row(self, kind, name, oid, gaps):
        unknown = [*self.unknown, *gaps]
        blocking = [text for text in unknown if not text.startswith("it can go only after")]
        verdict = "keep" if self.reasons else "unknown" if blocking else "needs-proof" if self.proof else "clear"
        found = {"kind": kind, "name": name, "oid": oid, "verdict": verdict}
        return {**found, "reasons": self.reasons, "proof_needed": self.proof, "unknown": unknown}


def judge_history(repo, tip, oids, what, found):
    """Find commits that would be left without a lasting ref."""
    if oids is None:
        found.unknown.append(f"{what} is missing, so past work can't be ruled out")
    merged = contains(repo.target, tip)
    lost, work, remote = [], [], []
    for oid in sorted({tip, *(oids or ())}):
        if commit(oid) is None:
            continue  # Already collected. There is nothing left to lose, and nothing to prove either.
        holders = repo.holders(oid)
        if holders is None:
            found.unknown.append(f"the history in {what} could not be traced")
            return
        if holders & repo.lasting:
            continue
        # Proof that a squash or rebase merge took the tip also covers the commits it was built from.
        (remote if holders else work if not merged and contains(tip, oid) else lost).append(oid[:12])
    if lost:
        found.reasons.append(f"{what} is the last trace of {len(lost)} commits: {', '.join(lost[:5])}")
    if work:
        found.proof.append(f"no ref that stays holds {len(work)} commits of this work: {', '.join(work[:5])}")
    note = f"only remote-tracking refs hold {', '.join(remote[:5])}. Check that the host keeps them"
    if remote and note not in found.unknown:
        found.unknown.append(note)


def judge_branch(repo, ref, removing_paths):
    found = Findings()
    if not ref.startswith("refs/heads/"):
        found.reasons.append("give a full local ref, refs/heads/...")
        return found.row("branch", ref, "", [])
    if ref not in repo.refs:
        return {**found.row("branch", ref, "", []), "verdict": "absent"}
    oid, symbolic = repo.refs[ref]
    if symbolic:
        found.reasons.append(f"it is a symbolic ref to {symbolic}")
    pointing = [name for name, (_, to) in repo.refs.items() if to == ref]
    if pointing:
        found.reasons.append(f"{', '.join(pointing)} points to it")
    if ref == repo.target_ref:
        found.reasons.append("it is the target")
    short = ref[len("refs/heads/") :]
    if any(name.endswith(f"/{short}") and name.startswith("refs/remotes/") for name in repo.defaults):
        found.reasons.append("it is a default branch")
    for entry in repo.worktrees:
        if entry.get("branch") == ref and os.path.realpath(entry["worktree"]) not in removing_paths:
            found.reasons.append(f"it is checked out in {entry['worktree']}")
        elif entry.get("branch") == ref:
            found.unknown.append(f"it can go only after the worktree {entry['worktree']}")
    if ref in repo.in_progress:
        found.reasons.append(f"an unfinished operation will return to it: {repo.in_progress[ref]}")
    if (git("symbolic-ref", "--quiet", "HEAD", cwd=repo.common, check=False) or "").strip() == ref:
        found.reasons.append("it is the primary checkout's or bare repository's HEAD")
    if not contains(repo.target, oid):
        found.proof.append(f"its tip {oid[:12]} is not in the target. A squash or rebase merge needs the host's record")
    judge_history(repo, oid, reflog(repo.common, ref), "its reflog", found)
    return found.row("branch", ref, oid, repo.gaps)


def registered_folder(repo, real):
    """The private Git folder of a linked worktree, or None when the path holds something else now."""
    link = Path(real, ".git")
    if link.is_symlink() or not link.is_file():
        return None
    folder = os.path.realpath(git("rev-parse", "--absolute-git-dir", cwd=real).strip())
    try:
        back = Path(folder, "gitdir").read_text(encoding="utf-8", errors="surrogateescape").strip()
    except OSError:
        return None
    inside = os.path.dirname(folder) == os.path.realpath(os.path.join(repo.common, "worktrees"))
    # The way back can be relative, from the private folder.
    return folder if inside and os.path.realpath(os.path.join(folder, back)) == str(link) else None


def judge_worktree(repo, path):
    real, found = os.path.realpath(path), Findings()
    entry = next((item for item in repo.worktrees if os.path.realpath(item["worktree"]) == real), None)
    if entry is None:
        found.reasons.append("Git has no worktree registered there")
        return found.row("worktree", path, "", [])
    head = entry.get("HEAD", "")
    if os.path.islink(path):
        found.reasons.append("the path is a link")
    here = os.path.realpath(os.getcwd())
    if here == real or here.startswith(real + os.sep):
        found.reasons.append("it is the current checkout")
    if "locked" in entry:
        found.reasons.append("it is locked")
    if entry is repo.worktrees[0]:
        found.reasons.append("it is the primary checkout or the bare repository")
        return found.row("worktree", real, head, repo.gaps)
    if not os.path.isdir(real):
        found.reasons.append("its folder is missing or can't be reached")
        return found.row("worktree", real, head, repo.gaps)
    folder = registered_folder(repo, real)
    if folder is None or "prunable" in entry:
        found.reasons.append("what is there now is not the worktree that Git registered")
        return found.row("worktree", real, head, repo.gaps)
    busy = [name for name in ONGOING if Path(folder, name).exists()]
    if busy:
        found.reasons.append(f"an operation is unfinished: {', '.join(busy)}")
    if Path(folder, "modules").exists():
        found.reasons.append("its private Git folder holds submodule repositories")
    if "detached" in entry:
        found.proof.append("its HEAD is detached. Only a delivery's own auxiliary checkout may go like this")
    if not head.strip("0"):
        found.reasons.append("it has no commit yet")
        return found.row("worktree", real, head, repo.gaps)
    if not contains(repo.target, head):
        found.proof.append(f"its commit {head[:12]} is not in the target")
    # `git status` runs clean filters, which are programs the repository's settings name.
    # Those in the person's own or the system's settings, such as Git LFS, are theirs to trust.
    filters = git("config", "--show-scope", "--get-regexp", r"^filter\..*\.(clean|process)$", cwd=real, check=False)
    if any(line.split("\t")[0] not in ("system", "global") for line in (filters or "").splitlines()):
        found.reasons.append("the repository sets its own Git filters, so its files were not compared")
    else:
        judge_files(real, found)
    judge_history(repo, head, reflog(folder, "HEAD"), "its HEAD reflog", found)
    judge_history(repo, head, pseudo_refs(folder), "its FETCH_HEAD, ORIG_HEAD or similar", found)
    private = [name for name in ("refs/bisect", "refs/worktree", "refs/rewritten") if Path(folder, name).exists()]
    if private:
        found.reasons.append(f"it has refs of its own: {', '.join(private)}")
    return found.row("worktree", real, head, repo.gaps)


def judge_files(path, found):
    """Count, but never name, files that removal would lose."""
    counts, warnings = {"changed": 0, "untracked": 0, "ignored": 0}, []
    status = git(
        "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching", cwd=path, warnings=warnings
    )
    fields = iter(status.split("\0"))
    for field in fields:
        if not field:
            continue
        code = field[:2]
        counts["untracked" if code == "??" else "ignored" if code == "!!" else "changed"] += 1
        if "R" in code or "C" in code:
            next(fields, None)  # The old name of a rename follows as its own field.
    found.reasons += [f"{count} {kind} paths" for kind, count in counts.items() if count]
    flagged = [line for line in git("ls-files", "-v", "-z", cwd=path).split("\0") if re.match(r"[a-zS] ", line)]
    if flagged:
        found.reasons.append(f"{len(flagged)} files have edits hidden from status by skip-worktree or assume-unchanged")
    if any(line.startswith("160000 ") for line in git("ls-files", "-s", "-z", cwd=path).split("\0")):
        found.reasons.append("it has submodules")
    for folder, names, files in os.walk(path, onerror=warnings.append):
        if folder != path and (".git" in names or ".git" in files):
            found.reasons.append("it holds another repository")
            break
    if warnings:
        found.unknown.append("some of its files could not be read, so they may hold work")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", required=True, help="where the work should have landed, as a ref or commit")
    parser.add_argument("--branch", action="append", default=[], help="a full local ref, repeatable")
    parser.add_argument("--worktree", action="append", default=[], help="a linked worktree's path, repeatable")
    parser.add_argument("--also-removing", action="append", default=[], help="another full ref that is going too")
    args = parser.parse_args(argv)
    short = [ref for ref in args.also_removing if not ref.startswith("refs/")]
    if short:
        parser.error(f"give {short[0]} as a full ref, such as refs/remotes/origin/topic")
    if not args.branch and not args.worktree:
        parser.error("name at least one --branch or --worktree")
    try:
        repo = Repository(args.target, {*args.branch, *args.also_removing})
        rows = [judge_worktree(repo, path) for path in args.worktree]
        # A worktree that has to stay keeps its branch in use.
        leaving = {row["name"] for row in rows if row["verdict"] in ("clear", "needs-proof")}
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
