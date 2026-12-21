---
name: start-task
description: Set up or resume a dedicated Git branch and worktree before editing a repository. Use when starting an ordinary code, test, or documentation change in a shared checkout, or when asked to isolate a task.
license: MIT
metadata:
  workflow-version: "3"
---

# Start a Task in a Worktree

For an implementation request, resolve the checkout before the first edit or command that writes into the project. When a delivery workflow owns allocation, follow its rules from the start and use its assigned checkout. For a question, plan, or read-only review, leave the checkout as found.

1. Identify the intended repository, starting revision (or unborn branch before the first commit) and any local inputs the task needs. Inspect `git status --short --branch` and `git worktree list --porcelain`. Follow project and host conventions for branch names, worktree paths and chat attachment.
2. Reuse a checkout assigned to this task after verifying its path, branch, current changes and expected HEAD state. In an assigned detached worktree, check its history against the intended base, then branch at its current HEAD to preserve task commits on resume. Resolve unexpected divergence before switching revisions. Honor an explicitly chosen checkout or branch. If the assigned branch exists and is free, use `git worktree add <path> <branch>`. A clean primary checkout or a similar branch name alone does not establish ownership.
3. For a new task in a shared checkout, choose a fresh path and branch. Check branch names against both refs and `git worktree list --porcelain`, which also lists branches that have no commits yet. With a base commit, run `git worktree add -b <branch> <path> <base>`. When the task starts before the repository’s first commit, use `git worktree add --orphan -b <branch> <path>` with a Git version that supports it. If unavailable, report the setup limitation and preserve the primary checkout. Resolve a missing requested base before allocating. Leave other sessions’ branches, files and stashes alone. When the task needs uncommitted inputs, copy only the in-scope changes into the task checkout and verify them against the source. If those inputs cannot be distinguished from someone else’s edits, resolve that ambiguity before proceeding.
4. Verify the absolute path and that the worktree inventory associates the task branch with this checkout alone. Check the starting commit when one exists. For an unborn branch, confirm `git symbolic-ref --short HEAD` names it and `git status --short --branch` still reports no commits. Use its absolute path for subsequent edits, tests and handoffs. Report the branch and path so the session can resume there.

A setup-only request ends with the checkout ready. Otherwise continue the original task within its authorized scope.
