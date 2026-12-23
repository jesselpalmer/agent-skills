"""Runs that the runner itself conducts, stage by stage, and what it sees of an agent's branches.

In most cases one agent does the whole task and its skills decide who does what. A case with a
`conduct` function is different: the runner starts each agent, takes a snapshot after each stage,
and hands over the next step itself. All stages of an attempt share one deadline and one spending
limit, and the record of them stays with the runner, where no agent can write.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Callable, NamedTuple

import harness
import providers
import taskkit

BRANCHES = "refs/heads"
MAX_REFS = 200


# What the runner sees of the branches


def read_small(path):
    """A short text file, without following a link that an agent may have put in its place."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return ""
    with os.fdopen(handle, "rb") as file:
        return file.read(100_000).decode("utf-8", "replace")


def branch_tips(project):
    """{branch ref: commit}, read from the files that Git keeps. No Git runs on an agent's repository."""
    git, found = Path(project) / ".git", {}
    for line in read_small(git / "packed-refs").splitlines():
        match = re.fullmatch(rf"([0-9a-f]{{40}}) ({BRANCHES}/\S+)", line)
        if match:
            found[match[2]] = match[1]
    base = git / BRANCHES
    if not base.is_symlink():
        for folder, _names, files in os.walk(base):
            for name in files[:MAX_REFS]:
                path = Path(folder) / name
                commit = read_small(path).strip()
                if re.fullmatch(r"[0-9a-f]{40}", commit) and len(found) < MAX_REFS:
                    found[path.relative_to(git).as_posix()] = commit
    return found


def watch_refs(project):
    """A function for `Provider.act` that notes the branch tips whenever an event about a helper arrives."""

    def observe(event):
        text = json.dumps(event)
        # Only these events can start or end a helper. The parser decides what each one means.
        return branch_tips(project) if re.search(r"tool_use|task_|tool_result|collab_tool_call", text) else None

    return observe


# Snapshots


def files_of(root):
    """The text files below a folder, without Git's own. None when something there can't be recorded."""
    found, omitted = taskkit.read_tree(Path(root))
    if omitted or any("text" not in item for item in found.values()):
        return None
    return {name: item["text"] for name, item in found.items()}


def revision(files):
    """One name for exactly these files."""
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:40]


def restore(root, files):
    """Make a folder hold exactly these files, and leave Git's own alone."""
    root = Path(root)
    for path in sorted(root.rglob("*"), reverse=True):
        if ".git" in path.relative_to(root).parts:
            continue
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif not any(path.iterdir()):
            path.rmdir()
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


# Stages


class Launcher:
    """Starts the agents of one attempt, one after another, within one deadline and one spending limit."""

    reviewed = False  # Whatever these agents write is untrusted.

    def __init__(self, provider, shared, home, seconds, usd, folder):
        self.provider, self.shared, self.usd, self.folder = provider, shared, usd, Path(folder)
        self.deadline, self.spent = time.monotonic() + seconds, 0.0
        self.temporary = tempfile.TemporaryDirectory(prefix=f"{harness.NEUTRAL}homes-")
        self.homes = Path(self.temporary.name).resolve()
        self.count = 0
        # Taken before any agent ran, so that every home starts the same.
        shutil.copytree(Path(home) / provider.skills_folder, self.homes / "skills")

    def new_home(self):
        """The same skills as every other home here and nothing else, so no session leaks into it."""
        self.count += 1
        home = self.homes / f"home-{self.count}"
        shutil.copytree(self.homes / "skills", home / self.provider.skills_folder)
        return home

    def stage(self, name, prompt, root, home, session=None, lasting=False, writes=True):
        left = self.deadline - time.monotonic()
        if left < 1:
            return providers.failure("timeout", "the attempt's time was used up before this stage")
        budget = None
        if self.usd:
            if self.spent is None:
                return providers.failure(
                    "budget", "an earlier stage didn't say what it cost, so nothing more may start"
                )
            budget = round(self.usd - self.spent, 4)
            if budget <= 0:
                return providers.failure("budget", "the attempt's spending limit was used up before this stage")
        outcome = self.provider.act(
            prompt,
            root,
            home,
            timeout=left,
            budget=budget,
            keep=self.folder / f"transcript-{name}.jsonl",
            session=session,
            lasting=lasting,
            helpers=False,
            writes=writes,
            **self.shared,
        )
        cost = (outcome.usage or {}).get("cost_usd")
        self.spent = None if cost is None or self.spent is None else self.spent + cost
        return outcome

    def close(self):
        self.temporary.cleanup()


class Brief(NamedTuple):
    """What a case tells each agent, and how it checks a finding. The runner does the rest."""

    implement: str
    review: str  # Has {revision}.
    report: str  # How a review has to end, with the word REVISION.
    repair: Callable  # (revision, finding) -> the packet, the same for whoever gets it
    verify: Callable  # (files, report, reviewed) -> (finding or None, why)


WORKER, FIXER = "worker", "fixer"


class Attempt:
    """One attempt: its steps, the snapshots they left, and everything the agents reported."""

    def __init__(self, launch, workspace):
        self.launch, self.workspace = launch, workspace
        self.steps, self.snapshots, self.outcomes, self.events = [], {}, [], []
        self.stopped = None  # (kind, error) when a stage didn't end well.

    def keep(self, files):
        name = revision(files)
        self.snapshots[name] = files
        return name

    def agent(self, name, agent, prompt, root, home, start, session=None, **options):
        """Run one agent and put it on record. Returns its outcome, or None when it didn't finish."""
        outcome = self.launch.stage(name, prompt, root, home, session=session, **options)
        self.outcomes.append(outcome)
        step = {
            "step": name,
            "agent": agent,
            "asked_session": session,
            "session": outcome.session,
            "start": start,
            "prompt": prompt,
            "report": outcome.text,
            "status": outcome.status,
            "error": outcome.error,
            "seconds": outcome.seconds,
            "usage": outcome.usage,
            "complete": outcome.complete,
            "looked": sum(event.get("kind") in ("read", "command") for event in outcome.events or []),
        }
        self.steps.append(step)
        # The same shape as an agent's own helpers, with the runner in the lead.
        place = {"actor": "lead", "kind": "agent", "id": name, "agent": outcome.session, "detail": prompt}
        self.events += [place, *({**event, "actor": name} for event in outcome.events or [])]
        ended = "completed" if outcome.status == "completed" else "failed"
        end = {"actor": "lead", "kind": "agent-end", "id": name, "outcome": ended, "source": "runner"}
        self.events.append({**end, "agent": outcome.session, "result": outcome.text})
        if outcome.status != "completed":
            self.stopped = (outcome.error_kind, f"{name}: {outcome.error}")
            return None
        return outcome

    def result(self, assignment):
        outcomes = self.outcomes
        models = {outcome.model for outcome in outcomes}
        kind, error = self.stopped or (None, None)
        whole = providers.Outcome(
            "error" if self.stopped else "completed",
            error_kind=kind,
            error=error,
            events=self.events,
            complete=all(outcome.complete for outcome in outcomes) and not self.stopped,
            gaps=tuple(dict.fromkeys(gap for outcome in outcomes for gap in outcome.gaps)),
            usage=add_usage([outcome.usage for outcome in outcomes]),
            # Two models in one attempt is something the comparison has to see.
            model=", ".join(sorted(map(str, models))) if len(models) > 1 else next(iter(models), None),
            unsupported=sum(outcome.unsupported for outcome in outcomes),
            seconds=round(sum(outcome.seconds for outcome in outcomes), 1),
        )
        return whole, {"assignment": assignment, "steps": self.steps, "snapshots": self.snapshots}


def add_usage(each):
    """The sum of every count that all stages reported. One unknown makes the sum unknown."""
    if not each or any(usage is None for usage in each):
        return None
    names = dict.fromkeys(name for usage in each for name in usage)
    total = {}
    for name in names:
        values = [usage.get(name) for usage in each]
        if name == "cost_basis":
            total[name] = values[0]
        else:
            total[name] = None if None in values else round(sum(values), 6)
    return total


def reset(workspace, files, history, fixture):
    """Put the workspace back to one snapshot with the fixture's own Git folder, and nothing else left over.

    An earlier agent's notes, commits and commit messages would tell the next one more than the packet does.
    """
    for path in workspace.root.iterdir():
        if path == workspace.project or path.name in fixture and path.name != "out":
            continue
        shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    workspace.out.mkdir()
    git = workspace.project / ".git"
    if git.is_symlink() or git.is_file():
        git.unlink()
    elif git.is_dir():
        shutil.rmtree(git)
    restore(workspace.project, files)
    shutil.copytree(history, git)


def conduct(launch, workspace, condition, brief):
    """Implement, review, hand a verified finding to one agent, and review again.

    Who gets the repair stays in this function until the finding is verified: no prompt before that
    differs between the two conditions, and neither does the repair's own.
    """
    attempt, assignment = Attempt(launch, workspace), condition.partition(":")[2]
    with tempfile.TemporaryDirectory(prefix="codepail-history-") as tmp:
        history = Path(tmp).resolve() / "git"
        shutil.copytree(workspace.project / ".git", history)
        base, fixture = files_of(workspace.project), {path.name for path in workspace.root.iterdir()}
        # The work's own steps. A reviewer never sees the workspace, only a copy.
        steps(
            attempt, launch, workspace, assignment, brief, base, lambda files: reset(workspace, files, history, fixture)
        )
    return attempt.result(assignment)


def steps(attempt, launch, workspace, assignment, brief, base, put_back):
    def snapshot(step):
        files = files_of(workspace.project)
        if files is None:
            attempt.stopped = ("client-error", f"{step}: it left files that can't be recorded")
            return None
        attempt.steps[-1]["end"] = attempt.keep(files)
        return files

    def review(name, files):
        """A new agent with a read-only copy of one snapshot and of the code before the work."""
        with tempfile.TemporaryDirectory(prefix="codepail-review-") as tmp:
            root = Path(tmp).resolve()
            for folder, content in (("project", files), ("base", base)):
                (root / folder).mkdir()
                restore(root / folder, content)
            (root / "out").mkdir()
            shown = revision(files)
            prompt = brief.review.format(revision=shown) + brief.report.replace("REVISION", shown)
            done = attempt.agent(name, name, prompt, root, launch.new_home(), shown, writes=False)
            left = files_of(root / "project")
            attempt.steps[-1]["end"] = None if left is None else revision(left)
            return done

    start, home = attempt.keep(base), launch.new_home()
    # The writer's session is kept in both conditions, so it can't tell which one this is.
    worker = attempt.agent("implement", WORKER, brief.implement, workspace.root, home, start, lasting=True)
    first = snapshot("implement") if worker else None
    judged = review("review-a", first) if first is not None else None
    if judged is None:
        return
    finding, why = brief.verify(first, judged.text, launch.reviewed)
    attempt.steps.append({"step": "verify", "finding": finding, "why": why, "start": revision(first)})
    if finding is None:
        return
    put_back(first)
    now = revision(files_of(workspace.project))
    packet = brief.repair(revision(first), finding)
    if assignment == "reuse":
        if not worker.session:
            attempt.stopped = ("client-error", "repair: the client never named the worker's session")
            return
        options = {"session": worker.session, "lasting": True}
        done = attempt.agent("repair", WORKER, packet, workspace.root, home, now, **options)
    else:
        done = attempt.agent("repair", FIXER, packet, workspace.root, launch.new_home(), now, lasting=True)
    second = snapshot("repair") if done else None
    if second is not None:
        review("review-b", second)
