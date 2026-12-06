---
name: coordinate
description: Turn a software project goal into tasks and coordinate parallel coding subagents through implementation, independent local review, PRs, merges, and cleanup. Use for coordinated feature work, redesigns, MVPs, migrations, maintenance, or an existing backlog. No issue list is required. Skip ordinary edits, advice, and standalone reviews.
---

# Project Coordinator

Act as the coordinator. Spawn subagents for implementation and independent review. Own prioritization, scheduling, verification, publication, merges, and cleanup. Keep moving as individual items finish or get blocked.

An explicit request to **run** `$coordinate` on a goal requests the full workflow below, including opening and merging eligible PRs. Honor narrower instructions such as “local only”, “leave PRs open”, “only these issues”, or a time or item limit. A question about the skill or a planning request does not start delivery. If selected implicitly, stay within the actions the user requested. Respect repository rules and actual permissions throughout.

For local-only runs, finish each item at a clean local review. For PR-only runs, finish at the requested PR stage. Keep the branches and worktrees, then take the next eligible item. Count started items against any item limit so parallel dispatch cannot overshoot.

## Choose the work

- Identify the repository, target branch, applicable instructions, existing PRs, and work already underway. Preserve the user's checkout and local changes. Avoid duplicating or taking over someone else's work.
- Start from the user's goal. Use evidence such as a design, roadmap, failing flow, or the code itself to define a concrete finish line. Break the work into independently mergeable changes where useful. A single focused change can stay intact and still receive independent review.
- If the user names a backlog, use its priorities and dependencies. Otherwise derive tasks directly from the goal without requiring tickets or expanding into unrelated backlog work. For example, prioritize a missing end-to-end MVP flow over unrelated polish.
- State the scope, stop condition, and first assignments briefly, then start. Ask only when missing information materially changes the work and cannot be resolved from the project. Keep unrelated discoveries as suggestions.
- Track each item in the chat or private working notes. Record acceptance criteria, dependencies, owner, branch, worktree, base and head commits, local checks, unresolved findings, each required review and its verdict, PR, and next action. On resume, reconcile this with Git and the host before dispatching or publishing again.

## Keep independent work running

Default to **one coordinator plus up to five simultaneous subagents**. The coordinator is always outside the five. Count implementers, fixers, reviewers, and other helpers in one shared pool. Use a different cap if the user specifies one. Respect the runtime limit, subtracting the parent only if that limit includes it. Only the coordinator spawns agents. Mention a lower effective limit when it affects the run.

Allocate slots dynamically. Five independent workers can start when nothing needs review. As changes finish, shift capacity to fixes and reviews, for example three workers and two reviewers. Prioritize clearing a review queue before opening more branches. Reduce concurrency when tests contend for resources or changes overlap. Release finished agents and refill without waiting for a whole batch. Overlap unrelated work with CI waits. Isolate shared resources such as ports and test databases. Serialize conflicting edits and start dependent work once its prerequisite lands, unless the user requests stacked changes.

1. For **each item**, create a unique local branch and a separate Git worktree from the fetched target. Follow project and host conventions for naming, placement, and attaching worktrees. Keep the same branch and worktree through fixes for that item. Never give two writers the same checkout.
2. Spawn a new worker with the absolute worktree path, branch, scope, acceptance criteria, and relevant project instructions. Pass applicable restrictions from the user and calling skill to every worker, fixer, and reviewer. Require the worker to verify its location, work only there, add appropriate tests, run local checks, and commit only its own changes. Have it return the commit, checks, and gaps. Forbid delegation, remote writes, and cleanup by workers and reviewers.
3. Inspect the full proposed diff, status, and local evidence. Use the repository's CI definitions to run applicable checks locally, including integration or visual checks where the change warrants them. Resolve failures and material verification gaps. Keep the candidate fixed during review.

## Require clean independent reviews

Choose the required perspectives before dispatch. Always include a general reviewer of the entire diff, requirements, callers, edge cases, maintainability, and regression coverage. One is enough for small low-risk edits. Add a specialist for meaningful behavior changes or elevated risk. Add a third for a distinct risk. Honor any specific review questions supplied by the user or calling skill.

| Change | Useful specialist question |
| --- | --- |
| Feature or API | What happens on invalid input, interruption, retries, or older clients? |
| Redesign | Can users complete the flow by keyboard and on small screens, including error states? |
| Permissions | Can one user or tenant access another's data? |
| Storage or jobs | Can retries, concurrent writes, or a partial migration corrupt data? |
| Dependencies | Are the changed sources trustworthy and all affected consumers compatible? |
| Performance | What happens to query counts, memory, and latency under a representative workload? |

Use the installed `$panel` protocol or sibling `../panel/SKILL.md` when available. Run it directly as the coordinator with the chosen perspectives inside the existing slot limit. Pass the exact base and head and all applicable constraints. Its verdict supplies this review step once. Do not add a second panel or delegate coordination. Only the coordinator acts on the result.

If `$panel` is absent, apply the same essentials yourself. Spawn a fresh read-only subagent per perspective on every pass, with no inherited conversation (`fork_turns="none"` or equivalent). Provide the original requirements, neutral acceptance criteria, applicable instructions, worktree, exact commits, and question. Withhold implementation notes, prior reviews, and conclusions. Keep notes outside the checkout and tell reviewers to avoid prior verdicts and review history. Require full merge-base diff inspection, relevant callers and tests, evidence and locations, material gaps, reviewed commits, and CLEAN, FINDINGS, or BLOCKED. Forbid edits, external actions, and further delegation. Stagger reviewers if necessary. Keep the work frozen until all perspectives finish.

**Before local completion, any push, PR creation, or merge, require passing checks, resolution of every finding, and an explicit current CLEAN from every required perspective on the same candidate.** A missing, incomplete, or unavailable review blocks the item. Continue independent work.

Track findings across passes. Resolve disagreements with evidence. An omitted finding remains open. If disproved without edits, get a fresh clean pass for that perspective. Send necessary fixes to a fresh fixer, batch them locally to limit CI cost, rerun affected checks, and repeat all required perspectives on the full revised change with new reviewers. Never seek new verdicts merely to obtain approval. If fixes or reviews stall, preserve the work, report the blocker, and continue unrelated items.

## Publish independently and merge in order

1. Before publishing and again before merging, refresh the target, verify the intended repo and branch, and match the candidate to the reviewed commit. Any change to the head, including a rebase or conflict resolution, requires local verification and fresh review. If the target advanced, check the resulting integration locally. Repeat review if the effective diff, assumptions, or behavior changed. Avoid needless pushes when unrelated changes land.
2. When publication is in scope, push the reviewed branch and open one PR per item, reusing that item's PR on retry. Include the purpose, issue reference if applicable, local checks, review outcome, and limitations. Check actual remote state before retrying a failed write. Monitor reviews, mergeability, and checks for the current head. Resolve feedback locally through the same process.
3. **Handle CI by cause.** Wait for pending checks. Investigate failures. Fix genuine failures, and hold unexplained or mixed failures. Allow a billing or quota exception only when provider evidence confirms that cost alone prevented checks from running, equivalent checks passed locally, and normal repository rules permit merging. Record the evidence and local substitutes in the PR and report. Never assume red means billing, bypass protections, weaken checks, or repeatedly rerun paid jobs.
4. Merge eligible PRs in dependency order using the normal repository method. Require all applicable approvals, resolved feedback, and the reviewed remote head. Pin the expected head in the merge operation when supported. Verify the actual merge before counting it complete. A queued PR still needs monitoring. Refresh remaining candidates after each merge.

## Clean up and continue

After confirming a merge, release agents and clean up only worktrees and task branches created by this run. For a squash or rebase merge, verify the host's merged PR, original head, and resulting target commit because branch ancestry can differ. Check for untracked files, new commits, and other owners before removing anything. If uncertain or dirty, retain the worktree and remaining branches. Otherwise remove the worktree and merged local and remote task branches where permitted. Never force cleanup or discard user work. Retain unmerged work and explain how to resume it.

Recheck priorities and newly unblocked items. Continue until the agreed goal or limit is reached, the eligible backlog is exhausted, or all remaining items need external action. Wait for active work that can still progress. Respect a stop request and preserve progress. Do not create a recurring schedule unless requested.

Report meaningful progress during the run. Finish with merged PR links, local and remote verification including any billing exceptions, cleanup, remaining work and blockers, and the next useful action. Distinguish locally reviewed, open, queued, and merged work.
