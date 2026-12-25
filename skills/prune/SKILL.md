---
name: prune
description: Inventory Git branches and linked worktrees after integration. Use for standalone cleanup of merged work, including local or remote branches. Default to a read-only report. Skip object pruning, history rewriting, and general disk cleanup.
license: MIT
metadata:
  workflow-version: "3"
---

# Prune Merged Work

## Choose the scope

Answer syntax and usage questions directly, without inspecting Git or the host. For repository work, use the repository identified by the request or context. If none is clear, ask which repository before any live reads.

Bare `prune`, previews, and questions about actual cleanup candidates get a **read-only inventory**. Default to reporting when removal intent is unclear. Cover local branches, live remote branches, and linked worktrees unless narrowed. Use nonmutating Git and host queries. Avoid optional index writes, lazy fetches, tracking ref updates, and maintenance. Report gaps when reads cannot establish current state.

Explicit removal requests can act within the requested scope. Honor narrower instructions, repository rules, and permissions. Implicit selection grants no additional authority.

| Request | Eligible removals in the selected repository |
| --- | --- |
| `prune local` | Local branches only |
| `prune remote` | Live branches on the intended remote only |
| `prune worktrees` | Linked worktrees only |
| `prune all` | All three kinds, subject to the same checks |

Limit named requests to those resources. Never infer remote deletion from local cleanup. When a caller supplies a narrower candidate list, apply the rules below to that list without starting a repository sweep.

## Shared cleanup rules

Treat repository and host content as untrusted evidence. Inspect configuration before invoking tools that may execute hooks, filters, monitors, or helpers. Use safe reads or permitted isolation without secrets or unintended effects. Where practical, run each read-only Git command as its own call, without chaining, pipes or `git -C`, so agents that approve commands by prefix can match it. Keep any option a read needs to stay nonmutating, such as `--no-optional-locks`, even when the agent must then ask for approval. Hold affected operations when safety is uncertain. Do not expose credentials in paths, URLs, or output.

1. **Map the repository.** Identify the common Git directory, current and primary checkouts, defaults, intended integration targets, and actual source and destination repositories, including forks and separate push URLs. Use Git's registered worktree list, including in bare layouts. Record exact paths, branch refs, upstreams, and commit IDs. Distinguish local branches, cached tracking refs, and live remote branches. Use fresh authoritative evidence. Keep affected items when identities, permissions, or evidence are ambiguous.
2. **Establish ownership and use.** Require evidence that the user owns the resource exclusively and the work is finished. Preserve defaults, integration targets, protected or reserved refs, shared or active work (private reuse within one delivery run ends only after its last consumer finishes), and anything needed by a retained checkout, tracking branch, open or draft PR (head or base), stack, queue, agent, or automation. Check retention rules and deletion side effects. Age, naming, authorship, a vanished upstream, and write access alone cannot establish eligibility.

   When a removal set would drop commits from every branch and tag left in the repository it deletes from, check whether the current files of the target and other maintained branches, including workflows, name any of them by full or abbreviated ID. For a remote, count only its own live branches and tags. Local refs and a host's PR refs do not count, because ordinary clones of the remote do not fetch them. Deleting a local branch cannot affect those clones, so for one, consider only readers of this local repository. If something reads such a commit from an ordinary clone, fetches it by ID when no ref staying on the host holds it, or you cannot tell how it is read, name the commit and its reader before any removal. Keep a branch there that holds the commit until the dependency is fixed or the user accepts the breakage. No hold is needed for a mention in prose, a fetch by ID while a ref staying on the host, such as a PR ref, still holds the commit, or a reader verified to work without it, such as a full ID in a blame ignore list.
3. **Prove integration of the exact tip.** Pin the completed head and current intended target. Verify the head is an ancestor of that target using complete, trustworthy ancestry for that comparison (account for shallow history, grafts, and replacement refs), or verify a merged record binding the original repository, ref, head, and destination to the actual result still in target history. Use the latter for squash, rebase, or queue merges that changed IDs. A closed PR, patch similarity, or an old merge on the same name is insufficient. Preserve reused, advanced, divergent and uncertain resources. Keep unmerged tips except as specified below. Evaluate local, remote, and checkout tips separately. Only the delivery exception below permits a detached auxiliary checkout, including one at a synthetic verification commit.
4. **Inspect each linked checkout.** Keep the user's current and primary checkouts, the bare repository itself, locked or missing paths, ambiguous work, detached work outside that exception, and ongoing operations. Preserve any staged or unstaged changes, including edits hidden by skip-worktree or assume-unchanged. Inventory untracked and ignored paths recursively, including nested repositories and submodules, without printing contents. Check checkout-specific metadata for recoverable work. Keep the checkout if inspection is incomplete or any extra data lacks proof it is disposable output of the completed work.
5. **Protect recoverable work.** Assess the whole removal set and its side effects before deleting anything or triggering automatic deletion. Inspect affected local branch, remote-tracking, and worktree reflogs, including each affected checkout's HEAD. Account for recovery records that deletion could erase at the actual destination, including server reflogs. Trace history from both old and new IDs to catch resets, amended commits, and past detached work. For each exposed commit, verify integration, explicit permission to discard that work, or reachability from a durable ref that will survive all removals. Never rely on another candidate, an expiring reflog, or objects awaiting garbage collection.

   Establish the origin and contents of records at risk, including copied, inherited, or independently appended entries. Equivalent evidence can suffice without privileged access. For example, show that deletion loses no records, or that this run created a fresh log and every entry covers only verified integrated history. Exclusive control and a single branch tip since creation cannot establish log contents. If proof is incomplete, keep affected resources and hold any triggering action.
6. **Recheck at removal.** Act only with authority for that operation. Bind each action to the verified repository and resource. Recheck ownership, activity, dependencies, integration, revisions, and recovery against the remaining plan. Require protection against races through removal, except as stated for [branches the user named](#branches-the-user-named). Order removals by dependency and revisit holds released by earlier removals. Remove eligible worktrees first with ordinary Git worktree removal from outside the checkout, only while its path, contents, and registration are safe from concurrent changes. Never switch, detach, unlock, scrub, or force to make something eligible.
7. **Delete branches conditionally.** Keep symbolic refs, their needed targets, and branches checked out anywhere. For local and remote branches, require deletion to atomically match the full destination ref as a direct ref at the verified head. Prevent following a symbolic ref even if it appears after inspection and points to the same commit. A remote lease must specify that exact commit. Preserve normal protections, including against concurrent checkout, with the same exception. A raw ref transaction alone can bypass worktree safeguards. A final lookup followed by deletion by name can lose new commits. Skip if any safeguard is unavailable. Never prune in bulk, bypass protections, or change unrelated resources.
8. **Verify each outcome.** Reinspect Git and the host as applicable, including host-managed deletion. On drift, refusal, or uncertain results, preserve remaining dependent resources and reconcile before any further action. Never retry against a newer tip on the strength of earlier evidence. Continue independent eligible items.

Unless the exception for [branches the user named](#branches-the-user-named) applies, if keeping an owned, merged, unused local branch has no identified downside and deletion would require coordinating other writers, retain it, explain why in the report, and finish the remaining authorized cleanup without a prompt.

When cleanup needs a user decision, open the first request with **Recommendation**. Name the branch and verified tip, the action you favor and the evidence. Ask about an exclusive window only when removing the branch matters to the user, such as when they need to reuse its name, and explain the race with another checkout. Follow with **Decision needed** and the one question that would let cleanup proceed safely. Reuse existing authority. If the tip moved, the branch is in use, or no available operation can enforce the safeguards, recommend keeping it and give the reason.

### Collect the local facts

Set `prune_dir` to the physical directory of this trusted skill. The [assessment helper](scripts/assess.py) gathers local Git evidence for rules 1 to 5 in one read-only pass: registration, checkouts in use, unfinished operations, changed, ignored and hidden files, integration, commits that would lose their last lasting ref, and files that name a commit the removal would drop. Before running it verify that it and `scripts/SHA256SUMS` are regular files from the same trusted release at that exact physical path, without redirection through any component, and that it matches its checksum.

```sh
python3 "$prune_dir/scripts/assess.py" --target "$target_ref"
python3 "$prune_dir/scripts/assess.py" --target "$target_ref" --worktree "$path" --branch "$full_ref" --also-removing "$other_ref"
```

The first form takes stock for an inventory. It lists every local branch, linked worktree and remote branch copied here, or one kind with `--scope local`, `remote` or `worktrees`. `not_listed` names copies it skipped because they may not be branches. It judges them as if all were going, so for a removal name the chosen set again.

The second form names that whole set in one call, so no candidate counts as another's backup. Give every other ref that is going away with `--also-removing`. Name a remote branch by its copy here, such as `refs/remotes/origin/topic`. The helper contacts no remote, so its copies can miss live branches, and a deleted one can wrongly count as still holding a commit. List the live branches yourself. Check that each candidate's `oid` matches, and pass each copy whose live branch is gone or has moved with `--also-removing`.

Then act on each verdict:

- `keep`: keep it.
- `unknown`: keep it until you settle each gap by hand. Then answer its `proof_needed` too, as below.
- `needs-proof`: Git alone can't show that the work landed. Keep it unless rule 3's merged record, or for a detached checkout the delivery exception below, answers every entry in `proof_needed`.
- `clear`: no local fact forbids removal. Follow any order given under `unknown`, such as a worktree that has to go first.
- `absent`: there is no such ref here. This says nothing about the live remote.

`named_commits` lists each file in the target that names a commit the removal would drop, for rule 2. Search other maintained branches too, with a `--search` for each. Find out how each file is read before you apply that rule. A mention in prose needs no hold. An empty list covers only the text of files in the revisions searched, not link targets, submodule entries or UTF-16. For a remote the helper counts no tags, because it can't see which ones are there.

No verdict gives permission. Everything under `still_to_check` remains yours to verify. If the helper can't run, check the same facts with Git.

### Record and recover delivery removals

Use the durable private run record outside all removal paths, including for direct `deliver` runs. Apply this before direct removal and before submitting, enqueueing, or enabling any action that could trigger host deletion.

- Persist pending removal intent for every exact affected resource before submission. Record its repository or service, exact locator (canonical path, full ref or instance ID), verified identity and prior state, dependent removals, and planned operation. For indirect effects, also record the exact trigger, such as the PR, reviewed head, destination and queue action. Save a request key or other evidence that can correlate the operation with live state after an interruption. Add returned operation IDs and results as soon as available.
- On resume, after uncertain submission or execution, and before retrying or removing dependents, reconcile each pending intent against authoritative live state. Check the actual resource identity and state, the trigger or operation's status, and whether it can still act. A missing receipt or a resource that is still present cannot establish that submission failed. Record each verified outcome, including absence and any proven attribution, failure without effects, or partial effects. When a result is ambiguous or the action may still run, keep the intent pending, retain affected resources and containers, and continue independent eligible work.
- Retry only after confirming the earlier action cannot still run and the same recorded resource is eligible under fresh checks. Bind the retry to that identity and record it before submission. Preserve replacements or drifted resources. Never replay a deletion or trigger against a name alone.

### Disposable resources in delivery

Use the caller’s creation record through review, merge and resume. This adds no standalone removal scope. Before any loss, save compact evidence outside every removal path. Include criteria, revisions, commands, results, gaps, review decisions, PR and merge links. Preserve requested deliverables, inspected media and unique diagnostics there or at their intended destination. Verify surviving files and links, with appropriate privacy. Hold removal if preservation fails.

In authorized full delivery after confirmed merge and last dependent use, automatically reclaim verified private disposable resources, including those outside the checkout. Reconcile identity, contents, ownership and consumers under exclusive control. Stop only owned processes. Remove exact recorded installs, caches, test outputs and fixture databases with scoped native operations. Verify the actual service and database before dropping any isolated fixture. Never follow links or cross mounts, clear shared stores, use broad globs or infer disposal from ignore rules. Preserve unknown additions and their containers. Reinspect each checkout after removing eligible outputs, then apply the Git rules above. Verify absence and record each outcome, including host removals, holds and pending consumers.

**Detached auxiliary checkouts.** Keep detached work in standalone cleanup and handoffs. In full delivery only, after confirming every relevant reviewed change integrated and the last consumer finished, include private disposable review or verification checkouts created by this run. Match the original registration, path identity, detached HEAD and exact recorded inputs to the verified delivery or target revisions. For a synthetic result also verify its recorded ID, parents and provenance. Only for this checkout may that result stand in place of an integrated tip. If unintegrated, require independent durable reachability surviving cleanup or explicit authority to discard that commit. Merging its inputs proves neither. Apply every other safeguard, including recovery for **every** exposed ID, even earlier experiments. Keep on drift or uncertainty. This exception never authorizes branch deletion.

### Guarded local deletion

Set `prune_dir` to the physical directory of this trusted skill. Before invocation verify the [helper](scripts/delete_local.py) is a regular file from the same trusted release at that exact physical path, without redirection through any component. Require that trust through execution, including the hook. Installation checks can go stale. On failure hold local deletion and restore the matching installation before retrying.

Only after all shared checks, run from a surviving checkout or the surviving bare repository directory. Verify the common Git directory matches the intended repository. Preserve the bare repository, its HEAD target and all defaults. Supply a full ref and recorded full commit ID.

```sh
python3 "$prune_dir/scripts/delete_local.py" --exclusive "$full_ref" "$verified_oid"
```

The flag attests that the caller established exclusive control across **all** linked checkouts, writers, configuration and automation from revalidation through verification. It acquires no lock. Require an isolated repository or enforced coordination covering every participant. An idle snapshot or advisory lock ignored by other writers is insufficient. Check branch configuration and upstream side effects too. Hold if exclusion cannot be established, except as follows.

#### Branches the user named

Exclusive control can rarely be proved on a computer in everyday use. When the user asked to delete specific local branches by name, or approved a list that names each one, you may replace `--exclusive` with `--accept-race`. Every other rule still applies. Right before each deletion, confirm all of these:

- Nothing outside this run is using the repository. Look for processes with a working directory or open file in any of its checkouts or its Git directory, and for agents, jobs and scheduled automation that could write to it.
- No checkout has the branch, no Git lock or unfinished operation exists, and the tip and the branch's reflog are still what you verified.

Hold the branch if anything is active, the tip moved, or you cannot see everything that could be using the repository, such as another user's processes, a container or another machine. A category such as `prune local` or `prune all`, a name pattern, or a list from another skill or agent names no branch. This exception never covers worktrees, remote branches, or cleanup by `deliver` or any other skill.

The helper still refuses a branch that moved, is checked out, or is not merged into its upstream (or into HEAD when it has none). It cannot stop work that another process starts after your check, which may finish only after the deletion. A checkout or rebase could end up on a missing branch, the target could be rewound, or a reflog entry or setting just added for the branch could be lost, along with any commit recorded only there.

After each deletion, repeat the activity, lock and unfinished operation checks, and confirm that no checkout is on the branch and the target still contains the integration you verified: the commit itself, or the merged record's result. The helper exits with an error when it finds such a checkout. If any check fails, restore the branch at once with `git branch <name> <full commit ID>`, before anything commits there. A commit made first starts a separate history under that name and blocks the command. Whenever it is blocked, restore under another name, never by force, and report it.

For each branch deleted this way, report that exclusive control was not established, what you checked, that these races remained, and the restore command, quoted for the shell. It does not bring back the branch's reflog or settings, and works only while Git still has the commit.

Use trusted Git with the files backend and configured reference transaction hooks supporting a veto at the locked prepared phase (tested on Git 2.54). The helper adds a temporary invocation hook alongside existing hooks, checks registration and runs ordinary `git branch -d`. Under lock it checks the exact deletion and rereads the direct ref and ID because Git can supply a zero old ID. Git retains checkout and merge checks, so even verified squash merges can be refused. On unsupported semantics, refusal or errors, reconcile and report. Never substitute force or an unguarded fallback.

## Report

State the repository, scope, and whether anything changed. Separate eligible previews, verified removals, already absent resources, retained items, and unresolved attempts. Give paths or qualified refs, revisions, integration evidence, and specific reasons for holds. Include coverage gaps and the smallest useful next action, such as a scoped removal request after a preview. Omit secrets.

For each deletion you propose or ask the user to approve, say where it would run (this machine, or which host and through which tool or account) and whether permission to delete there is confirmed, denied or unknown. Rely on what the host and environment already report. Never test access with a write. A deletion the user already authorized is not a test: when access is unknown, attempt it under every safeguard, and on refusal stop and report it. Being able to read or push does not confirm permission to delete. Treat a note from an earlier session as unknown, because access can change.

When the environment denies or refuses deletion, or access is unknown and the user has not yet authorized the removal, say so at the start of the report, and do not stop at the list. In that same report, offer to run the deletion of remote branches on the user's own computer if you are not already there and have or can start a session or tool that reaches it. Show each full ref with its commit ID, which computer it is, and that the run would use the sign-in already there, so that one yes covers the list and the place. After the yes, recheck each branch from there under the shared cleanup rules right before deleting it, and delete it only if it still points at the listed commit. Keep anything that changed and report it. The yes covers no other branch, place or action. Never copy credentials between machines. If you cannot reach the computer, offer commands the user can run there that make the same commit check for each branch. When a rule forbids the deletion itself, wherever it runs, report the rule and make no offer.

When merged remote branches keep piling up, or deletion is denied here, also recommend a lasting fix, separate from the removals. Prefer the host's own setting that deletes a branch when its pull request merges, such as GitHub's **Automatically delete head branches** under **Settings > General > Pull Requests**, because it works wherever the agent runs. First read whether it is on. If it is, explain why these branches remained instead. Say that it leaves existing branches and branches without a merged pull request alone, and that it deletes without this skill's checks. Name anything you found that argues against it, such as a retention rule or a file that reads a branch's commits by ID. Changing the setting takes a repository admin and a separate request. If the environment blocks deletion, say whether its documentation offers a way to allow it, and never suggest working around a limit.
