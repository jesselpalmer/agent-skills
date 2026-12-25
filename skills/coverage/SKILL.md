---
name: coverage
description: Find gaps in automated test coverage, rank them by regression risk, and add or strengthen tests. Use for coverage audits, missing cases in a diff or feature, and requests to raise coverage. Bare invocation adds local tests. Questions and audit-only requests stay read-only.
license: MIT
metadata:
  workflow-version: "3"
---

# Improve Test Coverage

Honor the requested feature, diff, metric, budget, and stopping point. For bare `coverage`, find and close the most consequential gaps in a coherent local change. For broad requests, state where you looked and why. Preserve existing work. This skill alone grants no permission to publish or merge.

For questions, plans, and audits, report findings without editing the checkout. Use existing evidence or run permitted checks in a disposable copy. For usage questions, just explain. Inspect commands and configuration before execution. Isolate untrusted code from credentials, live services, and user data.

For a standalone Git change, use the assigned task branch and worktree or create a dedicated pair from the intended base before a baseline or test can write into the project. Honor an explicitly chosen checkout and verify that any required uncommitted inputs are present in the task checkout. Leave unrelated edits at their source.

For a `deliver` run or coordinated delivery, use the trusted links below **before discovery or baseline allocations**. Start or continue Deliver’s pending allocation record, including copies, installs and reports. Reconcile interruptions before retry. Carry it into the selected route and reserve inputs through comparable and combined measurements. Then revisit deferred cleanup under that route. Ordinary local tests and audits stay independent.

## Find failures the suite would miss

1. Identify the revision and local changes in scope. Read the project’s test instructions, CI commands, coverage configuration, and nearby tests. For a diff, follow changed decisions into callers and existing tests outside the diff.
2. Establish a baseline with the relevant suite and existing coverage tooling where available. Record failures, skips, suite selection, and measurement scope. Check report freshness, omitted files, and whether all relevant suites contributed. Without reliable metrics, continue by tracing behavior and label the limits.
3. Compare expected behavior from contracts, callers, and documented regressions with what tests actually assert across layers. Look for missing branches, boundaries, error recovery, and side effects. A line can run while a regression goes undetected. For example, a retry test that checks only success could pass after a duplicate write.
4. Rank concrete failure scenarios by impact, likelihood, and strength of existing protection. Cite the code and nearest test, explain what could slip through, and name the assertion that would catch it. Separate confirmed gaps from uncertain requirements or incomplete evidence. For an audit, return the ranked evidence and any requested read-only review or handoff. Skip implementation.

## Reuse the right workflow

Choose the route **before editing**. Keep coupled gaps in one task checkout. A large gap list alone does not request parallel delivery, reviews, or PRs. If another workflow already owns delivery, apply the coverage steps inside its assigned scope and return evidence to that lead. Never start a second queue. Reuse a current review of the same result unless the user asks for another pass. The lead runs any requested re-review with fresh reviewers.

Choose again when the request grows. If the user asks for a PR, push or merge after local work has started or finished, take the matching delivery route below **before** pushing or opening a PR. Hand over the existing checkout, revision, check results and created resources as an adopted candidate. Passing tests and permission to open or merge do not replace that route’s independent review. A request for a local commit alone changes nothing. Only an explicit request to skip the review waives it. That replaces the route’s clean review requirement for this delivery alone. Keep every other check, and say in the PR and the final report that no independent review ran.

Read only the instructions needed for the route. Resolve linked siblings from this file’s physical location after following symlinks. Require the same trusted installation and matching workflow version. If a required step is unavailable, hold that step and anything dependent on it. Continue independent analysis, explain the gap, and suggest `python3 install.py coverage` from a compatible checkout for missing skills.

| When | What to reuse |
| --- | --- |
| Many gaps compete for a goal or overlap | Apply [triage](../triage/SKILL.md) to the evidence. Group duplicates, separate priority from readiness, and identify shared fixtures or prerequisites. Ranking alone stays read-only. |
| One change needs delivery, such as a PR | Follow [deliver](../deliver/SKILL.md) in full. Resolve authority and verify its review prerequisites before preparing a candidate. Apply the test steps below in its checkout. A request to open a PR stops with it open. |
| Several independent changes need coordinated delivery or the user requests parallel implementation | Follow [coordinate](../coordinate/SKILL.md) with a bounded queue. Keep coupled assertions together. Default to local only. Count discovery against the original limits. |
| Independent review is requested | Use [panel](../panel/SKILL.md) on the exact result. Ask which regressions still pass, whether assertions test the contract, and whether measurements are comparable. For an explicit panel, retain the default three perspectives unless the user specifies otherwise. During delivery fold the requested coverage review into its required review, preserving all required perspectives and renewing review after fixes. |
| A failing, missing, or stuck CI check affects the evidence | Use [ci](../ci/SKILL.md) for read-only diagnosis tied to the tested revision. Return findings to the current lead. Diagnosis grants no rerun or repair authority. |
| A handoff is requested or a larger run leaves work to resume | Use [wrap](../wrap/SKILL.md) for a read-only handoff with remaining risks, retained work, and the next check. |

Keep one lead and the narrowest applicable permissions, stopping point, and remaining budget across handoffs. Internal routing never activates direct invocation defaults. Honor explicit delivery instructions, including any tighter limits. Pass each item its revision, local inputs, failure scenario, expected assertion, baseline, and verification commands. Recheck that the gap still exists on the assigned candidate. Flag missing local inputs instead of testing a different change.

## Close and verify gaps

- Add or strengthen tests in the existing framework. Choose the smallest layer that exercises the real decision, including integration boundaries where the risk depends on wiring. Control time, randomness, and external effects. Assert observable outcomes and relevant absence of side effects. Avoid duplicating protection or mocking away the behavior.
- For an interactive control, exercise the user’s path to it. For example, expand a row to reveal Retry, activate the button, and assert the retry’s effect on that row. When behavior is per row, also assert that another row keeps its state.
- Make the fixture reproduce the failure window. For an in-flight edit, wait for dispatch, hold the response open, make the edit, then release the response. Assert what the contract promises for that edit, including its durable contents after any required follow-up save. Use a synchronous fixture when the contract is synchronous.
- To test checkpoint ordering, observe the state handed to the persistence callback. To test crash recovery, start a fresh instance through its normal loader against the same backing store. If the callback can precede commit, interrupt or fail the write in that window and assert recovery of the previous committed state. After a successful commit, assert recovery of the new state.
- Keep changes focused on tests and necessary fixtures. Preserve thresholds, exclusions, and existing assertions. If behavior contradicts a clear contract, demonstrate and report the defect. Keep a failing reproducer separate from passing changes unless requested. Fix production behavior only within scope. Flag ambiguous expectations instead of locking in accidental behavior.
- If an authorized production fix changes the UI, capture the affected states in the running app using safe sample data. Inspect screenshots or video for correctness and sensitive details before sharing. Include the verified captures with test results within the allowed audience. Withhold unsafe captures and report a blocker if safe proof is unavailable.
- Confirm new cases are discovered and run. Where practical, demonstrate that a plausible regression fails the new assertion for the expected reason using an isolated copy or a known broken revision. Run focused tests and the relevant broader checks on the intended code. Distinguish baseline failures, new failures, and unverified cases.
- Repeat comparable measurements with the same suite selection, instrumentation, and file scope. Report the metric, denominator, before and after, and any requested target still unmet. Explain incomparable results. When numbers are unavailable or unchanged, identify the specific regressions now caught.
- Across changes, verify the combined result on the actual target when merged. Label isolated combinations as prospective and identify their inputs. Never add percentages from separate runs or claim a combined target from individual passes.
- Review the diff for incidental artifacts. Report tests changed, commands and outcomes, blockers, and the highest remaining risks. When standalone Coverage creates or reuses a separate checkout, include its branch and absolute worktree path in the handoff, even if verification is blocked. If no meaningful gap is supported, explain the evidence and leave the suite alone.
