---
name: coordinate
description: Organize a software goal or backlog into parallel, independently reviewed changes. Use for coordinated features, redesigns, MVPs, migrations, and maintenance. Full runs can open and merge PRs. Skip ordinary single edits, advice, and standalone reviews.
metadata:
  workflow-version: "3"
---

# Project Coordinator

Own the queue and the shared agent budget. Stay the lead from first assignment through final reporting. Use the same lead for each item's delivery and review. A single item may stay intact.

## Establish the run

- Directly invoking `$coordinate` to implement a goal requests delivery through eligible merges and cleanup. Respect narrower instructions such as local only, leave PRs open, require green CI, or a time or item limit. Planning and questions do not start delivery. Implicit selection grants no extra authority.
- When another skill supplies a queue, inherit its scope, stopping point, restrictions, verification requirements, and reporting needs. Do not broaden the queue or reset any limits. Preserve the user's work and repository rules.
- Before allocating resources or dispatching, read [the single-item workflow](../ship/SKILL.md) and its required instructions. Resolve links from the **physical** location of each skill file after following symlinks. Use only siblings from this same trusted installation with matching workflow versions. If the chain is incomplete or incompatible, pause delivery and explain how to run `python3 install.py coordinate` from the current agent-skills release. Return any available audit results.
- For remote delivery, run Ship’s preflight early for the queue. Carry forward the evidence and decisions, updating per target and item.
- For a backlog, use its priorities and dependencies. For a goal, infer a concrete finish line from the design, roadmap, code, or failing flow. Split the work into independently mergeable changes. Check existing work and PRs before assigning anything. No ticket is required.
- State the scope, stopping point, and first assignments briefly. Resolve ordinary details from the project. Ask only about material ambiguities. Keep unrelated discoveries as suggestions.
- Start or continue the caller’s private run record before discovery or preflight allocations. Keep it outside the checkouts and retain its location for resume. Save the original goal, acceptance criteria, allowed actions, start time, absolute deadline, total limits, and usage. Update it before dispatch, including adoption of an existing PR. Record distinct items as they start, even if they leave no Git changes. Apply Ship’s pending and completed creation records here before and after each allocation, including queue-only resources, associated items and all consumers across items and final verification. Track pending actions and reconcile outcomes after each handoff.

## Schedule one shared pool

Default to **one coordinator plus up to five concurrent subagents**. Count workers, fixers, reviewers, and other helpers together. Honor the user's chosen cap and the runtime ceiling. Subtract the lead only if the runtime counts it. Only the lead spawns agents. Mention a lower effective limit when it affects the run.

Use the supplied ranking and per-item plan, filling gaps from project evidence. Build the same information directly for standalone runs. Before each dispatch and after changes to the target, scope, decisions or active work, refresh affected prerequisites, decision owners and outcomes, likely files, shared resources, acceptance and verification. Check actual overlap against active assignments. Resolve uncertain conflicts, isolate them or serialize. Update the record and parallel schedule.

Choose the highest-ranked executable selected work subject to ordering, capacity and follow-up below. Surface outstanding decisions or evidence checks and hold affected stages. Skip past blocked leaders only within the selection. Never substitute outside work to fill slots.

1. Count each distinct item when started, including adopted PRs, so parallel dispatch respects item limits. Resuming an item consumes no new item allowance. An item cap stops new dispatch while already started work continues to its requested stage, subject to time and stop limits.
2. Apply the single-item workflow **in this lead** to each ready item. Use a fresh worker for implementation and a fresh fixer for each repair round. Skip writers for candidates that need only verification. Give every worker and fixer the absolute worktree path, branch, criteria, prerequisites, overlap constraints, applicable limits, and verification steps. Spell out Ship’s proof requirements in each prompt. Ask for automated coverage, commands and results, observed behavior, and screenshots or video for UI changes. Require location verification, edits only in that checkout, and a return of the commit, evidence, and gaps. Forbid further delegation, remote writes, and cleanup. Never assign two writers to one checkout.
3. Release finished agents and refill slots immediately. Prefer ready fixes and reviews over opening more branches when work is waiting. Let the lead run the item's single independent review process within the same pool. Stagger perspectives when slots are scarce. With one helper, finish and release the writer before starting reviewers in sequence.
4. Serialize conflicting edits and isolate shared resources such as ports or test databases. Prepare dependent work early only when stacked changes were requested. Always merge in dependency order. Keep prerequisite branches while dependents need them. After a prerequisite lands, verify each dependent PR targets its intended destination and repeat the applicable delivery checks before merging it. When merging is outside scope, defer work that requires a merge and explain the order.
5. Treat waiting as a per-item state. While CI, reviews, or a merge queue are pending, advance unrelated work and revisit pending items. After a merge, refresh affected candidates before further delivery. Revisit deferred cleanup once dependents release a branch. Keep blocked work intact and continue independent items.

## Resume and finish

For each item track criteria, dependencies, owner, allowed stage, resource ownership, branch and path, base and head, checks, required perspectives and verdicts, unresolved findings, PR, and next action. On resume reconcile the record with Git, the host, and active agents. Keep the original deadline and consumed allowances. Recover missing limits from reliable evidence. Hold new starts if the remaining allowance is uncertain. Pause even ongoing time-limited work if the original deadline cannot be established. Reuse current evidence and avoid duplicate agents or PRs.

Never advance a change without the single-item workflow's checks and current clean review. Respect protections and keep unmerged work. A local-only or open-PR result counts as finished for that requested stage. Return each result to any calling skill for its own follow-up, including rescans, before marking the item complete.

Stop taking new items when the goal or limit is reached, eligible work is exhausted, or all remaining items are externally blocked. Honor stops promptly. Within the user's limits, monitor active work that can still progress. Preserve progress at a cutoff. Do not create a recurring schedule unless asked.

Check the original goal against the actual results before declaring success. Map each acceptance criterion to evidence and exact delivered revisions. For a merged goal, refresh the intended target and verify the combined behavior at that exact revision, including earlier work that may have been reverted. If unavailable, leave current target success unverified. For unmerged work, label any permitted isolated integration as prospective and name the inputs. Do not publish it or alter retained branches. If the combined result fails, route repairs through the same delivery and review checks within the remaining scope and limits or report the gap. If it cannot be checked, say so.

Carry deferred cleanup through resume and reconcile pending removals under Prune’s shared rules, including queue-only resources and host-triggered deletion. After each last use, including caller rescans and combined verification, run Ship’s cleanup again for released items within the original authority and limits. The coordinator also owns cleanup of disposable resources this run created for the queue, for caller follow-up or for private use across items. In authorized full delivery, automatically reclaim these under the same shared Prune rules referenced by Ship once all relevant merges are confirmed and the last checks and consumers finish. Assess recovery across the whole removal set. Preserve adopted or externally shared resources and anything needed for retries, investigation or resume. Record outcomes and surviving evidence locations.

Report meaningful progress. Finish with the stop reason and goal status (verified, partial, or unverified), including unmet criteria. A limit or an empty queue alone cannot establish success. List local, open, queued, merged, deferred, and blocked items. Check and retain each item’s proof across retries and cleanup. Include the test results and accessible UI captures in the final report. Include PR links, verification, exceptions, cleanup, retained work, and next actions.
