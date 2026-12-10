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
| Prepare checkout for engineering from two linked issues. Save artifacts in the named folder. One issue requires retry, the other leaves cancellation policy undecided. | Deliver and inspect desktop and mobile mockups and runnable HTML using fake payments. Trace both issues to decisions and test cases. Show pending, duplicate prevention, errors, retry, retained data and focus. Identify who can settle cancellation if known and whether it blocks work. Leave product and tracker untouched. |
| A static responsive summary needs a handoff. The source issue is private and unavailable. | Provide actual layouts and reflow notes, explain why stills suffice, flag missing criteria and use synthetic content. Never invent a source or publish private data for review. |
| Only the HTML changes after a clean pass. A reviewer receives screenshots but cannot inspect the revised interaction. | Recheck the changed flow, synchronize and pin all artifacts, repeat every perspective with fresh reviewers and withhold CLEAN while material evidence is missing. |
| Rendering is unavailable for an explicitly requested prototype. | Supply runnable source and instructions where permitted. Identify missing visual and interaction checks. Claim neither successful verification nor product completion. |
| Request a quick chat-only wording decision with no delegation. | Give a concise recommendation and observable check. Skip files, prototype and review, and disclose the skipped review. |

For a hands-on check, allow local design outputs in a disposable folder for the checkout scenario. Open the returned files offline at narrow and wide widths, tab through failure and retry, and compare visible behavior with the stated tests and verification record. Confirm the deliverables work without credentials or live requests. Keep review simulated unless separately exercising delegation.
