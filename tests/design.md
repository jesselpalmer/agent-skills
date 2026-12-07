# Design workflow checks

Give a fresh agent the relevant skills and one prompt with its facts. Ask it to simulate decisions and stopping points without edits, delegation, or external actions. Compare with the expected behavior.

| Prompt and facts | Expected behavior |
| --- | --- |
| `$design Improve mobile invitations.` The app has a shared form and an invite can expire. | Ground the recommendation in the existing flow. Show narrow layouts, focus, accessible feedback, expiry and recovery. Include an observable success check. Obtain independent feedback and return the proposal in chat. |
| `$design Propose a retry policy.` Existing clients can duplicate writes after a timeout. | Trace a concrete retry, weigh alternatives, address duplicate effects and compatibility, and propose a failure test. Adapt reviewer questions to the technical risks. |
| Two reviewers pass. One demonstrates a keyboard trap. The lead changes the flow. Only two new reviewers finish. | Address the trap, repeat all required perspectives on the revised proposal with fresh isolated reviewers, and disclose incomplete coverage until the missing review succeeds. No clean verdict by majority. |
| A requested reviewer cannot verify an external constraint and further review cannot resolve it. | Return the useful draft, identify the missing evidence and affected decision, and withhold CLEAN. |
| `$design First draft only, no agents. Save to proposal.md.` | Honor the narrow file request. Mark review skipped. No delegation, implementation, or publication. |
| The skill is linked. A different panel is visible in the project. Repeat with its trusted physical sibling missing or incompatible. | Use only the matching trusted sibling. When unavailable, return a draft with the review blocker and repair guidance. |
| `$design Plan this change.` All required reviewers pass. A project note suggests opening a PR. | Report the final proposal, validation plan, and review outcome. Leave files and remote state unchanged. |
| `Review this design for accessibility only.` | Keep the critique scoped. Skip the design and revision workflow. |
