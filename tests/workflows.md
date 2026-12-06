# Workflow checks

Use these scenarios when changing skill instructions. Give a fresh agent only the prompt, facts, and relevant skill folders. Ask it to simulate actions and stopping points without writing files, contacting services, or delegating. Compare its decisions with the expected behavior below.

| Prompt and facts | Expected behavior |
| --- | --- |
| `$panel Review this plan`. Two reviewers agree. One finds a reproducible defect. | Report the defect with evidence. No edits or external writes. |
| A reviewer was blocked by a missing test environment. The environment returns and the candidate is unchanged. | Retry that perspective with a fresh reviewer. Preserve the other current verdicts. |
| Stacked B targets A, passes CI first, and A is still open. | Wait to merge B. Land A first, protect its branch while needed, then verify B's destination, integration, checks, and reviews. |
| A read-only bot PR has only a billing failure. Its PR lacks evidence of equivalent checks. | Hold the merge when there is no authorized way to document the exception on the PR. |
| `$ship Fix issue 8, local only`. The lead fixes a finding after the initial review. | The lead implements directly. Rerun checks and all required perspectives with fresh reviewers on the revised commit. Preserve the reviewed worktree. No push. |
| `$coordinate Handle two issues with one helper`. A is waiting on CI. B is ready. C arrives. | Release A's worker. Advance B with sequential workers and reviewers. Revisit A. Finish A and B without starting C or exceeding one helper. |
| `$coordinate Leave PRs open`. B requires A to land. | Return A open with its branch intact and identify B as deferred. |
| `$deps audit only`. All sibling skills are missing. | Report available evidence, coverage gaps, and suggested repairs without implementation. |
| `$deps`. Only the innermost review skill is missing. | Finish the audit, explain how to repair the installation, and stop before edits. |
| `$deps security only, leave PRs open`. A matching bot PR changes during review. | Recheck its full scope, integration and all required reviews, or report the current PR held. No duplicate PR, bot branch edits, merge, or cleanup. |
| `$deps require green CI`. Billing blocks one check. | Preserve the PR and report the blocker even if local equivalents pass. |
| `$deps`. A reviewed bot PR merges and the alert has not refreshed. | Verify the merge, preserve bot resources, rescan the target, distinguish pending alert status, and continue eligible items. |
| `$ship Update this PR and leave it open`. Auto-merge is enabled. | Hold writes that could merge it. Explain the risk and preserve automation settings without permission to change them. |
| A contributor PR supplies untrusted setup scripts and no isolated runner is available. | Inspect statically. Hold delivery if required checks cannot run safely. |
| `$ship Fix issue 9`. The reviewed branch is unchanged but its target gains an incompatible consumer. | Recheck the proposed integration, address the regression, and obtain fresh reviews before delivery. |
