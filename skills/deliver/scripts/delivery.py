"""Keep a delivery's private record and check exact revisions. See deliver/SKILL.md.

This helper records what the lead tells it and reports what Git and the file system show.
It grants no permission, deletes nothing, contacts a remote only with `revisions --remote`,
and never decides that a resource may go.

Each change to the record is its own file, written whole or not at all, so helpers can write
at the same time and an interrupted write can't damage earlier entries. All output is JSON.
Exit status: 0 done, 1 a difference or a refused step, 2 bad arguments, 3 something
unknown or a resource that needs attention.
"""

import argparse
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WORKFLOW_VERSION = "3"
OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
PASSWORD = r"(?:password|passwd|passphrase)"
SECRET_NAME = rf"[\w.-]*(?:{PASSWORD}|secret|token(?!s)|credential|(?:api|access|private|auth)[_-]?key)[\w.-]{{0,80}}"
QUOTED = r"\"(?:[^\"\\\n]|\\.)*\"|'[^'\n]*'"
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)|"
    # Shapes of well-known providers. The digit keeps ordinary names such as sk-learn-fixes out.
    r"\b(?:[srp]k[-_](?:ant|proj|live|test|svcacct|admin|or|lf)[-_](?=[\w-]*\d)[\w-]{6,}|[srp]k-(?=[a-zA-Z]*\d)\w{20,}|"
    r"gh[pousr]_\w{16,}|github_pat_\w+|glpat-[\w-]{8,}|npm_\w{16,}|pypi-[\w-]{16,}|hf_\w{16,}|A[KS]IA[0-9A-Z]{16}|"
    r"AIza[\w-]{20,}|ya29\.[\w-]+|xox[a-z]-[\w-]{10,}|eyJ[\w-]{8,}\.[\w-]+\.[\w-]*)|"
    r"(?i:authorization)[\"']?\s*[=:]\s*[\"']?(?:\w+\s+)?[^\s\"']+|(?i:bearer)\s+[\w.~+/-]{12,}=*|"
    r"(?i:cookie)\s*:\s*[^\n\"']+|(?<!\S)(?:-u ?|--user[ =])(?!\d+:\d+(?!\S))[^\s:]+:\S+|"
    rf"(?<![\w.-])(?i:{SECRET_NAME})[\"']?\s*[=:]\s*(?:{QUOTED})|(?i:\b{PASSWORD})\s*:\s[^\n\"']+|"
    rf"(?<![\w.-])(?i:{SECRET_NAME})[\"']?\s*[=:]\s*[^\s\"',;]+|"
    rf"(?<![\w./-])--?(?i:{SECRET_NAME})\s+(?:{QUOTED}|[^\s-]\S*)|"
    r"(?<=://)(?!git@)[^/\s@]+(?=@)",
    re.DOTALL,
)
FINISHED = ("removed", "never created")
TOKEN_FILE = "codepail-delivery"  # In a worktree's private Git folder. It proves which run made it.


class Refused(Exception):
    """A step that would record something untrue or overwrite someone's work."""


def redact(value):
    """Remove anything shaped like a credential from text, or from all the text in a structure."""
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return SECRET.sub("[redacted]", value) if isinstance(value, str) else value


def git(*args, cwd, check=True):
    """Run Git without hooks, prompts, optional writes or replacement objects."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args]
    done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, errors="replace", check=False)
    if check and done.returncode:
        raise Refused(f"git {args[0]} failed: {redact(done.stderr.strip())}")
    return done.stdout.strip() if done.returncode == 0 else None


def repository(path):
    """The physical identity of a repository, which stays the same from every worktree."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=path)
    info = os.stat(common)
    return {"common_dir": os.path.realpath(common), "device": info.st_dev, "inode": info.st_ino}


def commit(name, cwd):
    return git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}", cwd=cwd, check=False)


def worktrees(cwd):
    found = []
    for block in (git("worktree", "list", "--porcelain", cwd=cwd) or "").split("\n\n"):
        entry = {line.split(" ", 1)[0]: line.partition(" ")[2] for line in block.splitlines()}
        if "worktree" in entry:
            found.append(entry)
    return found


def repository_filters(path):
    """Filter programs that the repository itself configures. `git status` would run them.

    Filters from the person's own or the system's settings, such as Git LFS, are theirs to trust.
    """
    found = git(
        "config", "--show-scope", "--get-regexp", r"^filter\..*\.(clean|smudge|process)$", cwd=path, check=False
    )
    return [line for line in (found or "").splitlines() if line.split("\t")[0] not in ("system", "global")]


# The record


def write_new(folder, name, data):
    """Write a file whole under a name nobody has used, or not at all."""
    handle, partial = tempfile.mkstemp(dir=folder, prefix=".partial-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        try:
            os.link(partial, folder / name)  # Fails when the name exists, so of two writers only one wins.
        except FileExistsError:
            raise
        except OSError:  # Some file systems have no hard links.
            with open(folder / name, "xb") as file:
                try:
                    file.write(data)
                    file.flush()
                    os.fsync(file.fileno())
                except OSError:
                    os.unlink(folder / name)
                    raise
    finally:
        os.unlink(partial)
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


class Record:
    def __init__(self, path):
        self.path = Path(os.path.realpath(path))
        try:
            self.about = json.loads((self.path / "about.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise Refused(f"no delivery record at {path}: {error}") from None
        if self.about.get("workflow_version") != WORKFLOW_VERSION:
            raise Refused(
                f"the record uses workflow version {self.about.get('workflow_version')!r} and this helper "
                f"{WORKFLOW_VERSION!r}. Finish the run with the release that started it."
            )

    @classmethod
    def create(cls, path, repo):
        path.mkdir(parents=True, mode=0o700)
        for name in ("events", "evidence"):
            (path / name).mkdir(mode=0o700)
        about = {"workflow_version": WORKFLOW_VERSION, "run": secrets.token_hex(8), "repository": repo}
        write_new(path, "about.json", json.dumps(about, indent=2).encode())
        return cls(path)

    def add(self, resource, change, claim=None, **facts):
        # Later than every entry so far, even if the clock went back.
        at = max([time.time_ns(), *(event["at"] + 1 for event in self.events()[0])])
        event = {"resource": resource, "change": change, "at": at, **facts}
        # The name can't collide unless it is a claim, which only one writer may make.
        name = f"0-{claim}.json" if claim else f"{at:020}-{secrets.token_hex(4)}.json"
        write_new(self.path / "events", name, json.dumps(event).encode())

    def events(self):
        found, damaged = [], []
        for path in (self.path / "events").glob("[0-9]*.json"):  # Skips writes that never finished.
            try:
                event = json.loads(path.read_text(encoding="utf-8"))
                found.append((event["at"], path.name, event["resource"], event["change"], event))
            except (OSError, ValueError, TypeError, KeyError):
                damaged.append(path.name)
        return [row[-1] for row in sorted(found, key=lambda row: row[:2])], sorted(damaged)

    def resources(self):
        """Every resource with its state, replayed from its events."""
        found = {}
        for event in self.events()[0]:
            name, change = event["resource"], event["change"]
            if change == "evidence":
                continue
            blank = {"id": name, "kind": None, "locator": None, "state": "unknown", "consumers": [], "history": []}
            item = found.setdefault(name, blank)
            item["history"].append(change)
            if change == "planned":
                item.update(
                    {key: event[key] for key in ("kind", "locator", "purpose", "creator", "disposal", "origin")}
                )
                item.update(state="pending creation" if event["origin"] == "ours" else event["origin"])
                item["consumers"] = list(event["consumers"])
            elif change == "created":
                if item.get("identity") and same(item["kind"], item["identity"], event["identity"]) == "replaced":
                    item["conflict"] = "two different identities were confirmed"
                item.update(state="created", identity=event["identity"], evidence=event.get("evidence"))
            elif change == "used" and event["consumer"] not in item["consumers"]:
                item["consumers"].append(event["consumer"])
            elif change == "released":
                item["consumers"] = [name for name in item["consumers"] if name != event["consumer"]]
                item["last_use"] = event["at"]
            elif change == "removing":
                item.update(state="pending removal", operation=event["operation"])
            elif change == "settled":
                item.update(state=event["outcome"], evidence=event["evidence"])
        return found

    def tracking(self, locator):
        """Unfinished entries for a place or anything inside it."""
        return [
            item
            for item in self.resources().values()
            if item["locator"]
            and item["state"] not in FINISHED
            and (item["locator"] == locator or (locator[0] == "/" and item["locator"].startswith(locator + "/")))
        ]

    def leaving(self, locator):
        """IDs of the resources pending removal at this place or around it."""
        return [
            item["id"]
            for item in self.resources().values()
            if item["state"] == "pending removal"
            and (item["locator"] == locator or (locator[:1] == "/" and locator.startswith(item["locator"] + "/")))
        ]

    def resource(self, name):
        found = self.resources().get(name)
        if not found:
            raise Refused(f"no resource {name} in this record")
        if not found["kind"]:
            raise Refused(f"the entry that planned {name} can't be read, so check it by hand and keep what it made")
        return found


# What is really there


def live(kind, locator, cwd):
    """The identity of a resource now, None when it is absent, or a reason it can't be told."""
    if kind == "branch":
        # The pattern also matches refs below it, such as refs/heads/topic/more.
        for line in git("for-each-ref", "--format=%(refname) %(objectname) %(symref)", locator, cwd=cwd).splitlines():
            name, oid, *symbolic = line.split()
            if name == locator:
                return {"oid": oid, "symbolic": "".join(symbolic), "born": first_entry(name, cwd)}
        return None
    if kind == "service":
        return "a service can only be checked with its own tools"
    try:
        info = os.lstat(locator)
    except FileNotFoundError:
        info = None
    except OSError as error:
        return f"can't look at {locator}: {error.strerror}"
    entry = next((item for item in worktrees(cwd) if item["worktree"] == locator), None) if kind == "worktree" else None
    if info is None:
        return None if entry is None else {"missing": True, "registered": True}
    found = {"device": info.st_dev, "inode": info.st_ino, "type": "link" if stat.S_ISLNK(info.st_mode) else "file"}
    if stat.S_ISDIR(info.st_mode):
        found["type"] = "folder"
    if kind == "path":
        # A deleted folder's number can go to the next one, so these tell whether it was ever touched.
        found.update(changed=info.st_ctime_ns, born=getattr(info, "st_birthtime", None))
    if kind == "worktree":
        found["registered"] = entry is not None
        found["token"] = worktree_token(locator)
        found["branch"] = (entry or {}).get("branch", "")
        found["head"] = (entry or {}).get("HEAD", "")
    return found


def first_entry(ref, cwd):
    """A mark of the first line in a branch's reflog. Deleting a branch deletes its reflog, so a later one differs."""
    try:
        with open(Path(repository(cwd)["common_dir"], "logs", ref), "rb") as log:
            return hashlib.sha256(log.readline()).hexdigest()[:16]
    except OSError:
        return None


def worktree_token(path):
    folder = git("rev-parse", "--absolute-git-dir", cwd=path, check=False) if os.path.isdir(path) else None
    try:
        return Path(folder, TOKEN_FILE).read_text(encoding="utf-8").strip() if folder else None
    except OSError:
        return None


def own_branches(record, cwd):
    """The branches checked out in worktrees that carry this run's token."""
    found = set()
    for entry in worktrees(cwd):
        if (worktree_token(entry["worktree"]) or "").startswith(f"{record.about['run']} "):
            found.add(entry.get("branch"))
    return found


def same(kind, was, now):
    """How two recorded identities differ: unchanged, moved on, or replaced by something else."""
    if not isinstance(was, dict) or not isinstance(now, dict):
        return "unknown"
    if kind == "branch":
        return "replaced" if now["symbolic"] else "unchanged" if was["oid"] == now["oid"] else "advanced"
    fixed = ("device", "inode", "type") + {"worktree": ("token",), "path": ("born",)}.get(kind, ())
    if any(was.get(key) != now.get(key) for key in fixed):
        return "replaced"
    if kind == "path":
        return "unchanged" if now.get("born") or was.get("changed") == now.get("changed") else "used"
    return "unchanged" if was.get("head") == now.get("head") and was.get("branch") == now.get("branch") else "advanced"


def compare(item, now, record, cwd):
    """Like same(), and tells a branch that moved from another one with its name."""
    was = item.get("identity")
    change = same(item["kind"], was, now)
    if item["kind"] != "branch" or change not in ("unchanged", "advanced"):
        return change
    kept_log = was.get("born") == now["born"]
    if change == "unchanged" and kept_log:
        # Without a reflog, only this run's own worktree tells the branch from a later one at the same commit.
        return change if now["born"] or item["locator"] in own_branches(record, cwd) else "used"
    grew = git("merge-base", "--is-ancestor", was["oid"], now["oid"], cwd=cwd, check=False) is not None
    if kept_log and now["born"] or item["locator"] in own_branches(record, cwd):
        return change if grew else "rewritten"
    return "unproven" if grew else "replaced"


def full_path(value):
    """An absolute path whose parent is real, so a link can't redirect what gets created there."""
    path = Path(os.path.abspath(os.path.expanduser(value)))
    if os.path.realpath(path.parent) != str(path.parent):
        raise Refused(f"{path.parent} is reached through a link. Use {os.path.realpath(path.parent)}")
    return str(path)


def assess(item, record, cwd):
    """What the live state says about one recorded resource, and what it can't say."""
    kind, state = item["kind"], item["state"]
    if not kind:
        return "unknown", "the entry that planned it can't be read. Check by hand and keep what it made"
    now = live(kind, item["locator"], cwd)
    if isinstance(now, str):
        return "unknown", now
    if state in ("adopted", "shared", "uncertain"):
        return "present" if now else "absent", f"{state}, so this run never removes it"
    if state == "pending creation":
        if now is None:
            return "absent", "confirm that its creation can't still finish before trying again"
        if kind == "worktree" and now.get("token") == f"{record.about['run']} {item['id']}":
            return "ours", "its private Git folder carries this run's token, so confirm it"
        if kind == "branch" and item["locator"] in own_branches(record, cwd):
            return "ours", "this run's own worktree has it checked out, so confirm it"
        return "unproven", "something has this name now. A name alone doesn't show who made it"
    if now is None:
        done = "the earlier removal finished" if state == "pending removal" else "nobody recorded its removal"
        return "absent", done if state not in FINISHED else "as recorded"
    change = compare(item, now, record, cwd)
    if state in FINISHED:
        return "present", "it was recorded as gone, so this may be someone else's. Keep it"
    if state == "pending removal":
        return change, "the earlier removal may still run. Check that before trying again"
    notes = {
        "unchanged": "matches its recorded identity",
        "advanced": "it has new commits or another branch since it was recorded, as after your own work",
        "rewritten": "it is the same branch with a rewritten history",
        "unproven": "it contains the recorded commit, but it may be a new branch with the same name. If it is this "
        "run's own, say how you know with confirm --evidence",
        "used": "the same place, used since. Show that nobody replaced it before removing it",
        "replaced": "this is another resource with the same name. Keep it",
    }
    return change, item.get("conflict") or notes.get(change, "it has no recorded identity")


# Commands


def start(args):
    repo = repository(args.repo)
    name = re.sub(r"[^\w.-]+", "-", Path(repo["common_dir"]).parent.name) or "repository"
    state = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    default = (
        Path(state).expanduser() / "codepail" / "deliver" / f"{name}-{time.strftime('%Y%m%d')}-{secrets.token_hex(3)}"
    )
    path = Path(os.path.realpath(Path(args.record).expanduser() if args.record else default))
    if os.path.lexists(path):
        raise Refused(f"{path} already exists. Pass it to the other commands to continue that run.")
    for entry in [*worktrees(args.repo), {"worktree": repo["common_dir"]}]:
        folder = Path(os.path.realpath(entry["worktree"]))
        if folder == path or folder in path.parents:
            raise Refused(f"{path} is inside {folder}, which cleanup may remove. Choose a path outside every checkout.")
    record = Record.create(path, repo)
    temporary = Path(os.path.realpath(tempfile.gettempdir()))
    notes = ["this is a temporary folder, which may not outlive the run"] if temporary in path.parents else []
    return {"record": str(record.path), "run": record.about["run"], "warnings": notes}, 0


def check_absent(kind, locator, tracked, cwd):
    if isinstance(live(kind, locator, cwd), dict):
        raise Refused(f"{locator} already exists, so this run can't have created it. Record it with --origin adopted")
    for item in tracked:
        if item["locator"] == locator and item["state"] not in FINISHED:
            raise Refused(f"{item['id']} already tracks {locator} as {item['state']}")


def plan(args):
    record = Record(args.record)
    check_repository(record, args.repo)
    locator = args.locator
    if args.kind in ("path", "worktree"):
        locator = full_path(locator)
    elif args.kind == "branch" and not locator.startswith("refs/heads/"):
        raise Refused("give a branch as a full ref, such as refs/heads/topic")
    elif args.kind == "service":
        locator = redact(locator)
    leaving = record.leaving(locator)
    if leaving:
        raise Refused(f"{', '.join(leaving)} is being removed, so nothing may start using {locator}")
    claim = None
    if args.origin == "ours":
        # Two writers that plan the same thing at once make the same claim, and one of them is refused.
        # Read the record once, so that both checks and the claim see the same entries.
        tracked = list(record.resources().values())
        check_absent(args.kind, locator, tracked, args.repo)
        claim = hashlib.sha256(locator.encode()).hexdigest()[:24]
        damaged = [name for name in record.events()[1] if claim in name]
        if damaged:
            raise Refused(f"{damaged[0]} planned {locator} and can't be read. Check by hand what it made")
        claim += f"-{sum(item['locator'] == locator for item in tracked)}"
    name = f"r-{secrets.token_hex(4)}"
    try:
        record.add(
            name,
            "planned",
            claim=claim,
            kind=args.kind,
            locator=locator,
            origin=args.origin,
            purpose=redact(args.purpose),
            creator=redact(args.creator),
            disposal=redact(args.disposal),
            consumers=redact(args.consumer or []),
        )
    except FileExistsError:
        raise Refused(f"another writer has just planned {locator} in this record") from None
    leaving = record.leaving(locator)
    if leaving:
        # The removal started at the same moment and may not have seen this entry.
        raise Refused(f"{name} was recorded, but {', '.join(leaving)} is being removed. Settle that removal first")
    return {"id": name, "locator": locator, "state": record.resource(name)["state"]}, 0


def confirm(args):
    record = Record(args.record)
    check_repository(record, args.repo)
    item = record.resource(args.id)
    if item["state"] not in ("pending creation", "created"):
        raise Refused(f"{args.id} is {item['state']}, so there is no creation to confirm")
    if item["kind"] == "service":
        if not args.identity:
            raise Refused("give a service's instance ID with --identity")
        identity = {"instance": redact(args.identity)}
    else:
        identity = live(item["kind"], item["locator"], args.repo)
        if not isinstance(identity, dict):
            raise Refused(identity or f"{item['locator']} does not exist")
    if item["state"] == "created" and item["identity"] == identity:
        return {"id": args.id, "state": "created", "identity": identity, "repeated": True}, 0
    if item["state"] == "created" and compare(item, identity, record, args.repo) == "replaced":
        raise Refused(f"{args.id} was confirmed with another identity. Keep both and find out which is ours")
    proven = item["kind"] == "worktree" and identity.get("token") == f"{record.about['run']} {args.id}"
    if not proven and not args.evidence:
        raise Refused("say how you know this run created it, with --evidence. Its name alone isn't proof")
    record.add(args.id, "created", identity=identity, evidence=redact(args.evidence or "the token in its Git folder"))
    return {"id": args.id, "state": "created", "identity": identity}, 0


def consumers(args):
    record = Record(args.record)
    adding, consumer = args.command == "use", redact(args.consumer)
    if not adding:
        record.add(args.id, "released", consumer=consumer)
    for _ in range(2 if adding else 0):
        # A removal can start at the same moment, so look again after saving the use.
        item = record.resource(args.id)
        leaving = record.leaving(item["locator"])
        if leaving or item["state"] in FINISHED:
            record.add(args.id, "released", consumer=consumer)
            raise Refused(f"{', '.join(leaving) or args.id} is going or gone, so nothing may start using {args.id}")
        if consumer not in item["consumers"]:
            record.add(args.id, "used", consumer=consumer)
    return {"id": args.id, "consumers": record.resource(args.id)["consumers"]}, 0


def check_unused(record, item):
    """Refuse while anyone still needs the resource, or something at or inside its place."""
    if item["consumers"]:
        raise Refused(f"{item['id']} is still used by {', '.join(item['consumers'])}")
    for other in record.tracking(item["locator"]):
        if other["id"] != item["id"] and (other["consumers"] or other["state"] in ("adopted", "shared", "uncertain")):
            raise Refused(f"{other['id']} is at or inside {item['locator']} and is still needed or not this run's")


def removing(args):
    """Persist the intent before anything that could delete the resource."""
    record = Record(args.record)
    check_repository(record, args.repo)
    item = record.resource(args.id)
    if item["state"] != "created":
        raise Refused(f"{args.id} is {item['state']}. Only a resource this run is known to have created can be removed")
    check_unused(record, item)
    verdict, note = assess(item, record, args.repo)
    if verdict == "used" and not args.evidence:
        raise Refused(f"{args.id}: {note}. Say how you know with --evidence")
    if verdict not in ("unchanged", "advanced", "rewritten", "used") and item["kind"] != "service":
        raise Refused(f"{args.id}: {verdict}, {note}")
    record.add(
        args.id,
        "removing",
        operation=redact(args.operation),
        before=live(item["kind"], item["locator"], args.repo),
        evidence=redact(args.evidence or ""),
    )
    try:
        check_unused(record, record.resource(args.id))
    except Refused:
        # Someone started using it at the same moment.
        record.add(args.id, "settled", outcome="created", evidence="nothing was removed, because it is in use again")
        raise
    note = "Intent saved. This is not permission: apply prune's shared cleanup rules before removing anything."
    return {"id": args.id, "state": "pending removal", "live": verdict, "note": note}, 0


def settle(args):
    record = Record(args.record)
    check_repository(record, args.repo)
    item = record.resource(args.id)
    now = live(item["kind"], item["locator"], args.repo)
    if args.outcome in FINISHED and isinstance(now, dict):
        raise Refused(f"{item['locator']} is still there")
    if args.outcome in FINISHED and now and item["kind"] != "service":
        raise Refused(now)
    allowed = {"removed": ("created", "pending removal"), "never created": ("pending creation",)}
    if args.outcome in allowed and item["state"] not in allowed[args.outcome]:
        raise Refused(f"{args.id} is {item['state']}, which can't become {args.outcome}")
    if args.outcome == "created" and (item["state"] != "pending removal" or not item.get("identity")):
        raise Refused(f"{args.id} is {item['state']}. Only a removal that failed without effects goes back to created")
    record.add(args.id, "settled", outcome=args.outcome, evidence=redact(args.evidence))
    return {"id": args.id, "state": args.outcome}, 0


def reconcile(args):
    record = Record(args.record)
    check_repository(record, args.repo)
    rows, open_items = [], 0
    for item in record.resources().values():
        verdict, note = assess(item, record, args.repo)
        settled = item["state"] in (*FINISHED, "adopted", "shared") and verdict != "unknown"
        normal = verdict in ("unchanged", "advanced", "rewritten", "used")
        steady = item["state"] == "created" and normal and not item.get("conflict")
        open_items += not (settled or steady)
        keep = ("id", "kind", "locator", "state", "consumers")
        rows.append({**{key: item.get(key) for key in keep}, "live": verdict, "note": note})
    damaged = record.events()[1]
    result = {"resources": rows, "needs_attention": open_items, "unreadable_entries": damaged}
    return result, 3 if open_items or damaged else 0


def worktree(args):
    """Create a branch and its own worktree from an exact commit, and record both around it."""
    record = Record(args.record)
    check_repository(record, args.repo)
    if commit("HEAD", args.repo) is None and not commit(args.base, args.repo):
        raise Refused("this repository has no commit to start from")
    base = commit(args.base, args.repo)
    if not base:
        raise Refused(f"{args.base} is not a commit here")
    git("check-ref-format", "--branch", args.branch, cwd=args.repo)
    path, ref = full_path(args.path), f"refs/heads/{args.branch}"
    if not Path(path).parent.is_dir():
        raise Refused(f"{Path(path).parent} is not a folder")
    if repository_filters(args.repo):
        raise Refused(
            "this repository sets its own Git filters, and a checkout would run them. "
            "If you trust them, create the worktree yourself and record it with plan and confirm"
        )
    for entry in worktrees(args.repo):
        # The primary checkout may hold ignored worktree folders by convention. Another linked one may not.
        if entry["worktree"] == path:
            raise Refused(f"{path} is already registered as a worktree")
    wanted, made = (("branch", ref), ("worktree", path)), []
    for kind, locator in wanted:
        check_absent(kind, locator, record.resources().values(), args.repo)  # Both, before either is recorded.
    for kind, locator in wanted:
        values = {"kind": kind, "locator": locator, "origin": "ours", "purpose": args.purpose, "creator": args.creator}
        given = argparse.Namespace(
            record=args.record, repo=args.repo, disposal="after merge", consumer=args.consumer, **values
        )
        try:
            made.append(plan(given)[0]["id"])
        except Refused:
            for name in made:
                note = "another writer has the worktree's path, so nothing was created"
                record.add(name, "settled", outcome="never created", evidence=note)
            raise
    git("worktree", "add", "--quiet", "-b", args.branch, path, base, cwd=args.repo)
    folder = git("rev-parse", "--absolute-git-dir", cwd=path)
    Path(folder, TOKEN_FILE).write_text(f"{record.about['run']} {made[1]}\n", encoding="utf-8")
    for name in made:
        note = f"created by this helper from {base}"
        confirm(argparse.Namespace(record=args.record, repo=args.repo, id=name, identity=None, evidence=note))
    result = {"branch": ref, "path": path, "base": base, "ids": {"branch": made[0], "worktree": made[1]}}
    return {**result, "note": "Repository hooks were not run."}, 0


def revisions(args):
    """Compare the recorded revisions with what is there now. Reads only."""
    differ, unknown, facts = [], [], {}
    for name in ("base", "head", "integration"):
        value = getattr(args, name)
        if value and not OID.fullmatch(value):
            raise Refused(f"--{name} needs a full commit ID, because a branch name can move")
        if value:
            facts[name] = commit(value, args.repo)
            if facts[name] is None:
                unknown.append(f"{name} {value} is not in this repository")
    if git("rev-parse", "--is-shallow-repository", cwd=args.repo) == "true":
        unknown.append("the history is shallow, so ancestry can't be proven")
    facts["repository"] = repository(args.repo)
    if args.record and Record(args.record).about["repository"] != facts["repository"]:
        differ.append("this is not the repository the record belongs to")
    if facts.get("base") and facts.get("head"):
        facts["merge_base"] = git("merge-base", facts["base"], facts["head"], cwd=args.repo, check=False)
        if facts["merge_base"] != facts["base"]:
            differ.append("the head does not contain the base")
    for label, name, expected in (("target", args.target, args.base), ("branch", args.branch, args.head)):
        if not name:
            continue
        facts[label] = commit(name, args.repo)
        if facts[label] is None:
            unknown.append(f"{label} {name} does not exist here")
        elif facts[label] != expected:
            ancestor = (
                git("merge-base", "--is-ancestor", expected, facts[label], cwd=args.repo, check=False) is not None
            )
            differ.append(
                f"{label} {name} {'advanced' if ancestor else 'was replaced'}: {expected} is now {facts[label]}"
            )
    if facts.get("integration"):
        facts["parents"] = git("rev-parse", f"{facts['integration']}^@", cwd=args.repo).split()
        inputs = {args.base, args.head}
        if not inputs <= set(facts["parents"]) and facts["integration"] != args.head:
            unknown.append(
                "the integration doesn't have the base and head as parents, so show another way what it holds"
            )
    for path in args.worktree or []:
        if commit("HEAD", path) != args.head:
            differ.append(f"{path} is not at the head")
        if repository_filters(path):
            unknown.append(f"{path} sets its own Git filters, which status would run, so its edits are unknown")
        elif git("status", "--porcelain", "--untracked-files=normal", cwd=path):
            differ.append(f"{path} has uncommitted changes")
        elif re.search(r"^[a-zS] ", git("ls-files", "-v", cwd=path), re.MULTILINE):
            unknown.append(f"{path} has files that hide their edits, by skip-worktree or assume-unchanged")
    if args.remote:
        # The commit each remote branch should have: as given, or that of the --branch or --target with its name.
        known = {re.sub(r"^refs/heads/", "", args.branch or ""): args.head}
        known[re.sub(rf"^(refs/heads/|(refs/remotes/)?{re.escape(args.remote)}/)", "", args.target or "")] = args.base
        wanted = {}
        for given in args.remote_ref or []:
            name, _, oid = given.partition("=")
            if oid and not OID.fullmatch(oid):
                raise Refused("--remote-ref needs a full commit ID after the =")
            name = re.sub(r"^refs/heads/", "", name)
            wanted[f"refs/heads/{name}"] = oid or known.get(name)
        names = list(wanted)
        found = git("ls-remote", "--refs", args.remote, *names, cwd=args.repo, check=False) if names else None
        if found is None:
            unknown.append(f"{args.remote} could not be read, or no --remote-ref was given")
        else:
            facts["remote"] = {ref: oid for oid, _, ref in (line.partition("\t") for line in found.splitlines())}
            for name, expected in wanted.items():
                there = facts["remote"].get(name)
                if there is None:
                    unknown.append(f"{name} is not on {args.remote}")
                elif expected is None:
                    unknown.append(f"{name} is {there} on {args.remote}. Say which commit it should be with NAME=ID")
                elif there != expected:
                    differ.append(f"{name} on {args.remote} is {there} and not {expected}")
    verdict = "differs" if differ else "unknown" if unknown else "matches"
    return {"verdict": verdict, "differs": differ, "unknown": unknown, "facts": facts}, {
        "differs": 1,
        "unknown": 3,
    }.get(verdict, 0)


def evidence(args):
    """Keep one redacted verification result where cleanup can't reach it."""
    record = Record(args.record)
    if not OID.fullmatch(args.revision):
        raise Refused("--revision needs the full commit ID that was checked")
    entry = {
        "criterion": args.criterion,
        "revision": args.revision,
        "ran": args.ran,
        "result": args.result,
        "note": args.note,
    }
    entry = {key: redact(value or "") for key, value in entry.items()}
    if args.file:
        data = Path(args.file).read_bytes()
        try:
            data = redact(data.decode("utf-8")).encode()
        except UnicodeDecodeError:
            entry["warning"] = "not text, so nothing was redacted. Look at it before sharing"
        name = f"{hashlib.sha256(data).hexdigest()[:12]}-{re.sub(r'[^A-Za-z0-9.-]+', '-', Path(args.file).name)[-60:]}"
        try:
            write_new(record.path / "evidence", name, data)
        except FileExistsError:
            pass  # The name holds the content's digest, so this is the same file again.
        entry.update(file=name, sha256=hashlib.sha256(data).hexdigest())
    record.add("evidence", "evidence", **entry)
    return entry, 0


def show(args):
    record = Record(args.record)
    events, damaged = record.events()
    proof = [
        {k: v for k, v in e.items() if k not in ("resource", "change", "at")}
        for e in events
        if e["change"] == "evidence"
    ]
    for entry in proof:
        path = record.path / "evidence" / entry.get("file", "")
        if entry.get("file") and (
            not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]
        ):
            entry["warning"] = "the saved file is missing or changed"
    return {
        **record.about,
        "resources": list(record.resources().values()),
        "evidence": proof,
        "unreadable_entries": damaged,
    }, 0


def check_repository(record, path):
    if repository(path) != record.about["repository"]:
        raise Refused("this is not the repository the record belongs to")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=".", help="any checkout of the repository (default: here)")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name, function, text, record=True):
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(function=function)
        if record:
            command.add_argument("record", help="the folder that `start` printed")
        return command

    command = add("start", start, "create a private record for one run", record=False)
    command.add_argument("--record", help="where to keep it (default: under ~/.local/state/codepail)")
    command = add("worktree", worktree, "create and record a branch with its own worktree")
    for name in ("--branch", "--base", "--path", "--purpose", "--creator"):
        command.add_argument(name, required=True)
    command.add_argument("--consumer", action="append")
    command = add("plan", plan, "record something before creating it")
    command.add_argument("--kind", choices=("branch", "worktree", "path", "service"), required=True)
    command.add_argument("--origin", choices=("ours", "adopted", "shared", "uncertain"), default="ours")
    for name in ("--locator", "--purpose", "--creator", "--disposal"):
        command.add_argument(name, required=True)
    command.add_argument("--consumer", action="append", help="who still needs it, repeatable")
    command = add("confirm", confirm, "record the exact identity of what was created")
    command.add_argument("id")
    command.add_argument("--evidence", help="how you know this run created it")
    command.add_argument("--identity", help="a service's instance ID")
    for name in ("use", "release"):
        command = add(name, consumers, f"{'add' if name == 'use' else 'remove'} a consumer of a resource")
        command.add_argument("id")
        command.add_argument("consumer")
    command = add("removing", removing, "record a removal before anything can trigger it")
    command.add_argument("id")
    command.add_argument("--operation", required=True, help="the exact command or host trigger")
    command.add_argument("--evidence", help="how you know a path that was used since is still the same one")
    command = add("settle", settle, "record a verified outcome")
    command.add_argument("id")
    command.add_argument("outcome", choices=("removed", "never created", "created"))
    command.add_argument("--evidence", required=True)
    add("reconcile", reconcile, "compare the record with what is there now")
    command = add("revisions", revisions, "check exact revisions before a review, push or merge", record=False)
    command.add_argument("--record")
    for name in ("--base", "--head"):
        command.add_argument(name, required=True)
    for name in ("--integration", "--target", "--branch", "--remote"):
        command.add_argument(name)
    command.add_argument(
        "--remote-ref",
        action="append",
        help="a branch to compare on --remote, as NAME=ID, or NAME alone for the --branch or --target, repeatable",
    )
    command.add_argument("--worktree", action="append", help="a checkout that should be clean and at the head")
    command = add("evidence", evidence, "keep a redacted verification result")
    for name in ("--criterion", "--revision", "--ran"):
        command.add_argument(name, required=True)
    command.add_argument("--result", choices=("pass", "fail", "gap"), required=True)
    command.add_argument("--note")
    command.add_argument("--file", help="output or a capture to copy into the record")
    add("show", show, "print the whole record")
    args = parser.parse_args(argv)
    try:
        result, status = args.function(args)
    except (Refused, OSError) as error:
        result, status = {"refused": str(error)}, 1
    print(json.dumps(redact(result), indent=2))
    return status


if __name__ == "__main__":
    sys.exit(main())
