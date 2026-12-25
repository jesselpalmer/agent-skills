"""Report what Git shows about possible removals, without changing anything. See prune/SKILL.md.

    python3 assess.py --target refs/remotes/origin/main
    python3 assess.py --target refs/remotes/origin/main --branch refs/heads/topic --worktree ../topic

With no candidate named, it takes stock of every local branch, linked worktree and remote branch that this
repository has a copy of, or of the kind given with --scope. It judges them as if all of them were going, so
name the ones you choose for the final answer. A remote branch is judged by its copy here, refs/remotes/...,
so compare the `oid` with the live branch.

The answer covers local Git facts only. "clear" means none of them forbids removal. It is not
permission, and `still_to_check` lists what Git can't show. "keep" always comes with reasons.
"needs-proof" means only that Git alone can't settle it, as after a squash merge or for a detached
checkout. Name every ref that is also going away, including remote ones, with --also-removing.
All candidates are judged together, so one never counts as another's only backup.

`named_commits` lists files that name, by full or abbreviated ID, a commit that the removal would drop from
every branch and tag left in the repository it deletes from. It looks in the target and in each --search.
`not_listed` names copies of something else than a branch, such as pull request refs, that stock-taking skips.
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
    "what reads each commit in `named_commits`, and readers in branches not searched or outside the repository",
    "records that only the host keeps, such as a remote branch's reflog",
    "retention rules, protected names and other effects of deletion",
    "everything here again, right before removal",
]
ONGOING = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply", "sequencer")

PASSING = ("refs/stash", "refs/bisect/", "refs/worktree/", "refs/rewritten/")
COPIED = ("refs/remotes/", "refs/prefetch/")
HERE = "this repository"
SHORTEST = 7  # Git's shortest default abbreviation. Anything shorter matches too much by accident.


class GitError(Exception):
    pass


def git(*args, cwd=".", check=True, codes=(0,), warnings=None, text=None):
    """Run a read-only Git command without hooks, helpers, lazy fetches or index refreshes."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args]
    done = subprocess.run(
        command, cwd=cwd, env=env, input=text, capture_output=True, text=True, errors="surrogateescape", check=False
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


def fetched():
    """What each remote's fetch settings copy where, as (remote, source, destination)."""
    found = []
    for entry in (git("config", "-z", "--get-regexp", r"^remote\..*\.fetch$", check=False) or "").split("\0"):
        key, _, value = entry.partition("\n")
        source, _, destination = value.lstrip("+").partition(":")
        if destination and not value.startswith("^"):
            found.append((key[len("remote.") : -len(".fetch")], source, destination))
    return found


class Repository:
    def __init__(self, target):
        self.common = git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        self.target = commit(target)
        if not self.target:
            raise GitError(f"the target {target} is not a commit here")
        self.target_ref = (git("rev-parse", "--symbolic-full-name", target, check=False) or "").strip()
        self.worktrees = listed_worktrees()
        self.refs, self.upstreams = {}, {}
        for line in git("for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)%00%(upstream)").split("\n"):
            if not line:
                continue
            name, oid, symbolic, self.upstreams[line.split("\0")[0]] = line.split("\0")
            self.refs[name] = (oid, symbolic)
        self.fetched = fetched()
        self.defaults = {symbolic for name, (_, symbolic) in self.refs.items() if name.endswith("/HEAD") and symbolic}
        self.head = (git("symbolic-ref", "--quiet", "HEAD", cwd=self.common, check=False) or "").strip()
        self.in_progress = branches_in_progress(self.common)
        self.named, self.held = {}, {}
        self.gaps = []
        if git("rev-parse", "--is-shallow-repository").strip() == "true":
            self.gaps.append("the history is shallow, so a missing ancestor proves nothing")
        if Path(self.common, "info", "grafts").exists():
            self.gaps.append("the repository has grafts, which change what counts as an ancestor")
        # A Git without this option repeats it back. Such a Git has only the files format.
        if git("rev-parse", "--show-ref-format", check=False) not in ("files\n", "--show-ref-format\n", None):
            self.gaps.append("the ref storage isn't the files format, so reflogs could not be read")
        self.remove(())

    def remove(self, removing):
        """Say which refs are going, before judging any of them."""
        self.removing = {name for name in removing if name in self.refs}
        # Refs that will still be there afterwards. A detached HEAD or a reflog is no lasting backup, and
        # neither is a symbolic ref or one that ends with the operation it belongs to.
        self.survivors = {
            name
            for name, (_, symbolic) in self.refs.items()
            if name not in removing and not symbolic and not name.startswith(PASSING)
        }
        # A copy of a remote ref can vanish at the next fetch, so on its own it proves little.
        self.lasting = {name for name in self.survivors if not name.startswith(COPIED) or name == self.target_ref}

    def sources(self, ref):
        """Every (remote, ref there) that the fetch settings could copy to this ref."""
        found = set()
        for remote, source, destination in self.fetched:
            start, star, end = destination.partition("*")
            if star and ref.startswith(start) and ref.endswith(end) and len(ref) >= len(start) + len(end):
                found.add((remote, source.replace("*", ref[len(start) : len(ref) - len(end)], 1)))
            elif ref == destination:
                found.add((remote, source))
        return found

    def origin(self, ref):
        """The remote and the branch there that a remote-tracking ref copies, or None when that isn't certain."""
        found = self.sources(ref)
        return found.pop() if len(found) == 1 and next(iter(found))[1].startswith("refs/heads/") else None

    def beside(self, remote):
        """Copies here of the branches that stay on a remote.

        A second copy of a branch that is going is no other branch. A local branch that a fetch may write to
        can hold work that the remote never got.
        """
        going = {self.origin(ref) for ref in self.removing}
        origins = {ref: self.origin(ref) for ref in self.survivors if ref.startswith("refs/remotes/")}
        return {ref for ref, origin in origins.items() if origin and origin[0] == remote and origin not in going}

    def other(self, ref):
        """Whether this may copy something else than a branch, as with pull request refs."""
        found = [source for _, source in self.sources(ref)]
        return any(name.startswith("refs/") and not name.startswith("refs/heads/") for name in found)

    def branch(self, ref):
        """The full name a ref's branch has in its own repository."""
        return ref if ref.startswith("refs/heads/") else (self.origin(ref) or (None, None))[1]

    def fixed(self, ref):
        """Reasons to keep a branch whatever happened to its work."""
        found = []
        if self.refs[ref][1]:
            found.append(f"it is a symbolic ref to {self.refs[ref][1]}")
        pointing = [name for name, (_, to) in self.refs.items() if to == ref]
        if pointing:
            found.append(f"{', '.join(pointing)} points to it")
        name = self.branch(ref)
        if ref == self.target_ref:
            found.append("it is the target")
        elif name and name == self.branch(self.target_ref):
            found.append("it has the target's name")
        if ref in self.defaults or any(
            default.startswith("refs/remotes/") and default.endswith(f"/{name[len('refs/heads/') :]}")
            for default in self.defaults
            if name
        ):
            found.append("it is a default branch")
        if self.head == ref:
            found.append("it is the primary checkout's or bare repository's HEAD")
        return found

    def inventory(self, scope):
        """Every branch and linked worktree of the kinds asked for, and the copies left out."""
        kinds = {"local": "refs/heads/", "remote": "refs/remotes/"}
        starts = tuple(start for kind, start in kinds.items() if scope in (kind, "all"))
        # A symbolic ref such as origin/HEAD is made here and has no branch on the remote.
        refs = [
            ref
            for ref, (_, symbolic) in self.refs.items()
            if starts and ref.startswith(starts) and not (symbolic and ref.startswith("refs/remotes/"))
        ]
        left_out = [ref for ref in refs if ref.startswith("refs/remotes/") and self.other(ref)]
        paths = [entry["worktree"] for entry in self.worktrees[1:]] if scope in ("worktrees", "all") else []
        return [ref for ref in refs if ref not in set(left_out)], paths, left_out

    def dropped(self):
        """Commits that no branch or tag would hold in the repository each removal deletes from."""
        going = {}
        for ref in self.removing:
            if ref.startswith(("refs/heads/", "refs/tags/")):
                going.setdefault(HERE, []).append(ref)
            elif self.origin(ref):
                going.setdefault(self.origin(ref)[0], []).append(ref)
            elif ref.startswith("refs/remotes/"):
                self.gaps.append(
                    f"{ref} isn't a copy of one branch on a configured remote, so its repository is unknown"
                )
        found = {}
        for place, refs in going.items():
            if place == HERE:
                staying = [ref for ref in self.survivors if ref.startswith(("refs/heads/", "refs/tags/"))]
                staying = [self.target, *(self.refs[ref][0] for ref in staying)]
            else:
                # Which tags the remote has can't be told from here, so none count.
                staying = [self.refs[ref][0] for ref in self.beside(place)]
            tips = [*(self.refs[ref][0] for ref in refs), *(f"^{oid}" for oid in staying)]
            listed = git("rev-list", "--stdin", text="\n".join(tips) + "\n", check=False)
            if listed is None:
                self.gaps.append(f"the commits that {place} would lose could not be listed")
            for oid in (listed or "").split():
                found.setdefault(oid, {})[place] = refs
        return found

    def find_named(self, revisions):
        """Files in these revisions that name a dropped commit. Contents are never shown."""
        dropped = self.dropped()
        if not dropped:
            return []
        starts = {}
        for oid in dropped:
            starts.setdefault(oid[:SHORTEST], []).append(oid)
        found = {}
        for revision in revisions:
            warnings = []
            # All of the tree counts, wherever this runs and wherever core.worktree points.
            # As text, so that a file marked binary isn't skipped. Only the matches themselves are read.
            options = (
                "--no-color",
                "--no-column",
                "--no-recurse-submodules",
                "--full-name",
                "-a",
                "-i",
                "-n",
                "-o",
                "-z",
                "-E",
            )
            pattern = f"[0-9a-f]{{{SHORTEST},}}"
            text = git(
                "grep",
                *options,
                "-e",
                pattern,
                commit(revision),
                "--",
                ":/",
                cwd=self.common,
                codes=(0, 1),
                check=False,
                warnings=warnings,
            )
            if text is None or warnings:
                self.gaps.append(f"{revision} could not be fully searched for commit IDs")
            # A path can hold a line break, but never the NUL that ends it.
            for path, line, word in re.findall(r"[0-9a-f]+:([^\0]+)\0(\d+)\0([0-9a-fA-F]+)\n", text or ""):
                word = word.lower()
                # An ID can touch other hex characters, as in ref1234567 or 1234567build.
                for start in range(len(word) - SHORTEST + 1):
                    for oid in starts.get(word[start : start + SHORTEST], ()):
                        found.setdefault((oid, revision, path), []).append(int(line))
        rows = []
        for (oid, revision, path), lines in sorted(found.items()):
            for place, refs in dropped[oid].items():
                holding = self.containing(oid)
                refs = sorted(ref for ref in refs if ref in (holding or refs))
                row = {"commit": oid, "dropped_from": place, "held_by": refs, "revision": revision, "path": path}
                rows.append({**row, "lines": lines[:5], "mentions": len(lines)})
                for ref in refs:
                    self.named.setdefault(ref, []).append(f"{path} names {oid[:12]}")
        return rows

    def containing(self, oid):
        """Every ref that reaches a commit, or None when that can't be told."""
        if oid not in self.held:
            found = git("for-each-ref", "--contains", oid, "--format=%(refname)", check=False)
            self.held[oid] = None if found is None else set(found.split("\n")) - {""}
        return self.held[oid]

    def holders(self, oid):
        """The refs that reach a commit and will stay, or None when that can't be told."""
        found = self.containing(oid)
        return None if found is None else found & self.survivors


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
    found, remote = Findings(), ref.startswith("refs/remotes/")
    kind = "remote-branch" if remote else "branch"
    if not ref.startswith(("refs/heads/", "refs/remotes/")):
        found.reasons.append("give a full ref, refs/heads/... or refs/remotes/...")
        return found.row(kind, ref, "", [])
    if ref not in repo.refs:
        return {**found.row(kind, ref, "", []), "verdict": "absent"}
    oid = repo.refs[ref][0]
    found.reasons += repo.fixed(ref)
    if ref in repo.in_progress:
        found.reasons.append(f"an unfinished operation will return to it: {repo.in_progress[ref]}")
    for entry in repo.worktrees:
        if entry.get("branch") == ref and os.path.realpath(entry["worktree"]) not in removing_paths:
            found.reasons.append(f"it is checked out in {entry['worktree']}")
        elif entry.get("branch") == ref:
            found.unknown.append(f"it can go only after the worktree {entry['worktree']}")
    named = repo.named.get(ref, [])
    if named:
        more = f" and {len(named) - 3} more" if len(named) > 3 else ""
        found.unknown.append(f"something may read a commit that would be dropped: {', '.join(named[:3])}{more}")
    if not contains(repo.target, oid):
        found.proof.append(f"its tip {oid[:12]} is not in the target. A squash or rebase merge needs the host's record")
    log = reflog(repo.common, ref)
    if not remote:
        judge_history(repo, oid, log, "its reflog", found)
        return found.row(kind, ref, oid, repo.gaps)
    # Deleting the branch deletes this copy's reflog too. When there is none, nothing here is lost.
    judge_history(repo, oid, log or (), "its reflog here", found)
    origin = repo.origin(ref)
    if not origin:
        found.reasons.append("it isn't a copy of one branch on a configured remote")
        return found.row(kind, ref, oid, repo.gaps)
    # Settings for where to push can point to a fork, which these copies say nothing about.
    fetches, pushes = (git("remote", "get-url", "--all", *to, origin[0], check=False) for to in ((), ("--push",)))
    if fetches is None or fetches != pushes:
        found.unknown.append(f"{origin[0]} pushes to another address than it fetches from, or has none to compare")
    tracking = [name for name in sorted(repo.survivors) if repo.upstreams[name] == ref]
    if tracking:
        found.unknown.append(f"{', '.join(tracking)} tracks it and stays")
    if not (repo.containing(oid) or set()) & repo.beside(origin[0]):
        found.proof.append(f"no other branch copied from {origin[0]} holds its tip")
    return {**found.row(kind, ref, oid, repo.gaps), "remote": origin[0], "remote_ref": origin[1]}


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
    try:
        return inspect_worktree(repo, path)
    except (GitError, OSError) as error:
        # One broken checkout shouldn't hide what is known about the others.
        found = Findings()
        found.unknown.append(f"it could not be inspected: {error}")
        return found.row("worktree", os.path.realpath(path), "", repo.gaps)


def inspect_worktree(repo, path):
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
    parser.add_argument(
        "--branch", action="append", default=[], help="a full local ref, or refs/remotes/... for a remote, repeatable"
    )
    parser.add_argument("--worktree", action="append", default=[], help="a linked worktree's path, repeatable")
    parser.add_argument("--also-removing", action="append", default=[], help="another full ref that is going too")
    parser.add_argument(
        "--scope",
        choices=("local", "remote", "worktrees", "all"),
        help="what to list when nothing is named (default: all)",
    )
    parser.add_argument(
        "--search", action="append", default=[], help="another maintained branch to search for commit IDs, repeatable"
    )
    args = parser.parse_args(argv)
    short = [ref for ref in args.also_removing if not ref.startswith("refs/")]
    if short:
        parser.error(f"give {short[0]} as a full ref, such as refs/remotes/origin/topic")
    listing = not args.branch and not args.worktree
    if args.scope and not listing:
        parser.error("--scope lists everything of a kind, so leave out --branch and --worktree")
    try:
        repo, left_out = Repository(args.target), []
        unusable = [name for name in args.search if not commit(name)]
        if unusable:
            raise GitError(f"{unusable[0]} is not a commit here, so it can't be searched")
        if listing:
            args.branch, args.worktree, left_out = repo.inventory(args.scope or "all")
        # A listed branch that has to stay anyway still counts as a backup for the others.
        staying = {ref for ref in args.branch if listing and (repo.fixed(ref) or not repo.branch(ref))}
        repo.remove((set(args.branch) - staying) | set(args.also_removing))
        named = repo.find_named(dict.fromkeys([args.target, *args.search]))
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
        "named_commits": named,
        "not_listed": left_out,
        "still_to_check": STILL_TO_CHECK,
    }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
