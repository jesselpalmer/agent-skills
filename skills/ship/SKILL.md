---
name: ship
description: Take one requested software change through implementation, independent local review, and at most one pull request. Use when the user invokes $ship or asks for this end-to-end workflow on a single fix, feature, issue, or existing PR. Stop after that task. Skip ordinary edits, standalone reviews, releases, and multi-item backlog work.
---

# Ship One Task

Own one outcome. Implement it yourself, use fresh subagents for independent review, and stop at the requested stage. The task can span several files or commits. Leave unrelated discoveries as suggestions. Never pick up the next issue.

## Establish the finish line

An explicit request to run `$ship` on a task requests one reviewed PR through merge and cleanup, subject to permissions and repository rules. Respect narrower instructions throughout.

| User request | Finish line |
| --- | --- |
| Local only | Keep the reviewed local commit and worktree. Make no remote changes. |
| Open a PR, leave it open, or draft PR | Create or update the one reviewed PR as requested. Keep it open and preserve the checkout. |
| Full run | Verify the merge, clean up eligible task resources, and stop. |

When selected implicitly, use only the stages the user requested. Questions and planning requests do not authorize execution. Deployment, releases, and package publication require separate instructions.

## Implement in isolation

1. Identify the task, acceptance criteria, repository instructions, and target branch. Check existing work, PRs, and local changes. If the target already satisfies the request, verify and report that without creating an empty PR. If an existing PR implements the change but still needs review or merge, continue through the requested stage.
2. For new work, create one dedicated branch and Git worktree from the current target. Follow host conventions for placement and attachment. If the user identified an existing branch, worktree, or PR, verify ownership, scope, and base, then continue there without duplicating it. Preserve unrelated edits. If the requested work depends on uncommitted changes, account for them explicitly before proceeding.
3. Make the smallest complete change. Reproduce a bug when feasible, add appropriate regression coverage, and exercise the affected behavior. Use project guidance and CI definitions to choose local checks. Inspect the full diff and commit only task changes. Record the exact base and head. Resolve failures or material verification gaps before publishing.

## Review locally before every push

Freeze the candidate. Always get a general review of the complete change for correctness, regressions, maintainability, and tests. For meaningful behavior changes or elevated risk, add a second perspective. For example, test keyboard navigation, trace tenant isolation, or check dependency compatibility. Add a third for another distinct risk.

Use the installed `$panel` protocol or sibling `../panel/SKILL.md` when available. Run it directly as the lead with those perspectives, exact commits, and applicable constraints. Its verdict supplies this review step once. The lead owns implementation and delivery.

If `$panel` is absent, spawn a fresh independent read-only subagent per perspective on every pass. Use `fork_turns="none"` or equivalent isolation. Give only original requirements, neutral acceptance criteria, applicable instructions, worktree, exact base and head, and assigned question. Withhold prior findings and conclusions. Keep notes outside the checkout and tell reviewers to avoid prior verdicts and review history. Require inspection of the full merge-base diff, callers, and tests. Collect reviewed commits, evidence, actionable findings with locations, material gaps, and CLEAN, FINDINGS, or BLOCKED. Forbid edits, publication, and delegation. Run in parallel when possible, otherwise sequentially.

Collect all verdicts before editing. Keep unresolved findings open even when omitted later. Resolve disagreements with evidence. If disproved without edits, get a fresh clean pass for that perspective. Batch fixes locally, rerun checks, and repeat all required perspectives with new reviewers on the full revised change.

**Before local completion, any push, PR creation or update, and merge, require passing local checks, resolution of every finding, and an explicit current CLEAN from every required perspective on the same candidate.** If fixes stall or independent review is unavailable or incomplete, keep the work and report the blocker.

## Finish once

1. Stop here for local-only work. Otherwise confirm scope, authorization, and the reviewed commit before pushing. Refresh the target before publication and merge. If it advanced, verify integration locally and repeat reviews if the effective change, assumptions, or behavior shifted. Any new head, including a rebase or conflict fix, invalidates prior checks and verdicts.
2. Push the reviewed branch and open or update **one** PR with the purpose, checks, review outcome, and limitations. Check remote state before retrying writes. Stop at the requested PR stage if applicable.
3. For a full run, monitor checks, approvals, and feedback. Route fixes through the local process. Wait for all pending checks on the reviewed head, including optional jobs. Before merging, require every applicable check to pass or qualify for the billing exception. Hold genuine, mixed, or unexplained failures.
   The billing exception applies only if provider evidence confirms cost alone prevented checks, equivalent checks passed locally, normal repository rules allow merging, and the user did not require green CI. Document the exception. Never bypass protections or repeatedly trigger paid runs.
4. Verify approvals, resolved feedback, mergeability, and the exact reviewed remote head. Use the normal merge method and pin the expected head when supported. Monitor a queued merge through confirmation or a concrete blocker.
5. After a confirmed merge, remove only clean, fully accounted-for worktrees and task branches created by this run, where permitted. For squash or rebase merges, verify the merged PR, original head, and resulting target commit. Preserve pre-existing, dirty, shared, or uncertain resources. Never force cleanup.

Report the outcome, evidence, review status, PR link if any, and cleanup. For unfinished work, include the branch, worktree, and next action. Stop.
