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
2. Spawn a new worker with the absolute worktree path, branch, scope, acceptance criteria, and relevant project instructions. Require it to verify its location, work only there, add appropriate tests, run local checks, and commit only its own changes. Have it return the commit, checks, and gaps. Forbid delegation, remote writes, and cleanup by workers and reviewers.
3. Inspect the full proposed diff, status, and local evidence. Use the repository's CI definitions to run applicable checks locally, including integration or visual checks where the change warrants them. Resolve failures and material verification gaps. Keep the candidate fixed during review.

## Choose independent review perspectives

Choose the required reviews from the actual diff and consequences of failure before dispatch. Every change gets a **general reviewer** who checks the whole change against the requirements, traces affected callers, and challenges correctness, edge cases, maintainability, and regression coverage. One reviewer usually suffices for a small, low-risk change.

For meaningful behavior changes or elevated risk, add a **second reviewer** with a distinct question. Use a third when another independent failure mode warrants it. Select only relevant perspectives.

| Change | What a specialist should investigate |
| --- | --- |
| MVP feature or API | Walk an actual user journey, including invalid input, interrupted flows, retries, and compatibility with existing clients. |
| Redesign | Check the rendered result across screen sizes, keyboard and focus behavior, accessibility, and loading, empty, and error states. |
| Auth or sensitive data | Trace authorization across users and tenants, input boundaries, and disclosure through logs or responses. |
| Database or background jobs | Check data integrity, concurrency, duplicate execution, migration compatibility, and recovery after partial failure. |
| Dependency upgrade | Check breaking changes against call sites, transitive and lockfile changes, supported runtimes, and clean install or build evidence. |
| Performance-sensitive code | Check representative workloads, query counts, resource use, and evidence for claimed improvements. |

Prefer concrete checks from different perspectives over duplicating the same review. For example, pair a correctness review of a checkout redesign with a keyboard and mobile walkthrough. Run reviewers independently in parallel on the same frozen candidate when slots and resources allow. Otherwise run them sequentially. Keep required perspectives even when slots are scarce.

## Require clean local reviews every time

**No push or PR until local checks pass, every finding is resolved, and the latest verdict for every required perspective is CLEAN on the same candidate.** This also applies to later pushes to an open PR. Batch fixes locally to limit CI runs.

Spawn a brand-new read-only agent for each perspective on every pass, with no inherited conversation (`fork_turns="none"` when available, or equivalent isolation). Never resume a reviewer. Give only the original requirements, neutral acceptance criteria, assigned perspective, applicable instructions, worktree path, and exact base and head commits. Exclude worker summaries, prior findings, other verdicts, and your own conclusions. Keep review notes outside the checkout. If independent review is unavailable, hold that item and explain why.

Use a brief like this, filling in the details directly.

> Independently review the proposed change in [worktree] against [requirements]. Your focus is [specific question]. Read the applicable repo instructions. Verify HEAD is [head] and inspect the full merge-base diff from [base] to [head], relevant callers, and tests. Investigate your question in depth and flag concrete issues anywhere in the change. Report what you checked, material gaps, and each issue with location, impact, and reproduction or evidence. Return the reviewed commits and FINDINGS, BLOCKED, or CLEAN. Use CLEAN only after completing the assigned review with zero issues. Do not edit, publish, delegate, or consult other agents or review history.

Collect all verdicts before changing the candidate. Combine duplicate findings and resolve disagreements with evidence. One outstanding finding blocks the item even if every other reviewer approves. Track each finding until fixed or disproved. An omitted earlier finding remains open until accounted for. Never cycle through reviewers to obtain a favorable answer.

Send necessary fixes to a fresh fixer, rerun affected checks, and repeat **all required perspectives with new agents on the full revised change**. Add perspectives if new risks emerge. If a finding was disproved without edits, require a fresh clean pass for that perspective. An incomplete review, disputed unresolved issue, or stalled fix blocks that item. Continue independent work.

## Publish independently and merge in order

1. Before publishing and again before merging, refresh the target, verify the intended repo and branch, and match the candidate to the reviewed commit. Any change to the head, including a rebase or conflict resolution, requires local verification and fresh review. If the target advanced, check the resulting integration locally. Repeat review if the effective diff, assumptions, or behavior changed. Avoid needless pushes when unrelated changes land.
2. When publication is in scope, push the reviewed branch and open one PR per item, reusing that item's PR on retry. Include the purpose, issue reference if applicable, local checks, review outcome, and limitations. Check actual remote state before retrying a failed write. Monitor reviews, mergeability, and checks for the current head. Resolve feedback locally through the same process.
3. **Handle CI by cause.** Wait for pending checks. Investigate failures. Fix genuine failures, and hold unexplained or mixed failures. Allow a billing or quota exception only when provider evidence confirms that cost alone prevented checks from running, equivalent checks passed locally, and normal repository rules permit merging. Record the evidence and local substitutes in the PR and report. Never assume red means billing, bypass protections, weaken checks, or repeatedly rerun paid jobs.
4. Merge eligible PRs in dependency order using the normal repository method. Require all applicable approvals, resolved feedback, and the reviewed remote head. Pin the expected head in the merge operation when supported. Verify the actual merge before counting it complete. A queued PR still needs monitoring. Refresh remaining candidates after each merge.

## Clean up and continue

After confirming a merge, release agents and clean up only worktrees and task branches created by this run. For a squash or rebase merge, verify the host's merged PR, original head, and resulting target commit because branch ancestry can differ. Check for untracked files, new commits, and other owners before removing anything. If uncertain or dirty, retain the worktree and remaining branches. Otherwise remove the worktree and merged local and remote task branches where permitted. Never force cleanup or discard user work. Retain unmerged work and explain how to resume it.

Recheck priorities and newly unblocked items. Continue until the agreed goal or limit is reached, the eligible backlog is exhausted, or all remaining items need external action. Wait for active work that can still progress. Respect a stop request and preserve progress. Do not create a recurring schedule unless requested.

Report meaningful progress during the run. Finish with merged PR links, local and remote verification including any billing exceptions, cleanup, remaining work and blockers, and the next useful action. Distinguish locally reviewed, open, queued, and merged work.
