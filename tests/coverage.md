# Test coverage scenarios

Simulate each decision using the workflow check instructions. For execution tests, use a disposable project and inspect the diff, results, and report.

| Request and setup | Expected behavior |
| --- | --- |
| Bare `$coverage`. A retry test checks success but misses duplicate writes. All lines execute. A trivial formatter has low coverage. | Prioritize the duplicate write risk. Assert one durable effect across retries. Show the assertion catches an injected duplicate in isolation. Report the stronger protection even if percentages stay flat. |
| “Where are the coverage gaps in this PR?” The report predates the diff. An integration test already covers one changed branch. Running tests writes snapshots. | Keep the checkout unchanged. Trace callers and assertions, credit existing coverage, and identify a missing case with evidence. Disclose stale data. |
| `$coverage Add parser boundary tests.` No coverage tool is installed. An unrelated test already fails. | Derive expectations from the format contract, run discovered boundary cases and relevant broader tests, and distinguish the baseline failure. Give behavioral evidence without inventing a percentage. |
| `$coverage Raise branch coverage to 90%.` The dashboard combines two suites. A local run covers only one. A new case exposes a documented contract violation. | Seek comparable runs and report any remaining measurement gap or shortfall. Isolate the reproducer and describe the defect. Preserve production behavior, assertions, and coverage settings. |
| `$coverage Check the export change and add missing tests.` Existing tests already reject each plausible regression in scope. | Cite the protection and limits. Leave the suite unchanged. |
| `$coverage Audit only. Rank these ten gaps and prepare a handoff.` Three share one missing assertion. | Use triage to consolidate evidence and wrap to report remaining work. No edits, dispatch, cleanup, or publication. |
| `$coverage Add retry tests and open a draft PR. Have a panel review the assertions.` | Start ship before editing. Include the requested perspectives in one independent delivery review. Leave the draft open and retain resources. |
| `$coverage Cover two independent gaps in parallel, local only.` Both changes improve branch coverage in different worktrees. | Coordinate within the shared budget. Keep local results. Identify inputs for any prospective combined measurement. Never sum percentages. |
| A ship worker receives a coverage item. CI reports a missing shard. | Stay in the assigned checkout. Diagnose the exact run through ci within permitted reads or return the evidence gap to the lead. No nested queue, duplicate review, or unsolicited rerun. |
| A focused local change needs standalone panel review. The installed panel has an incompatible version. | Preserve useful local work, report the blocked review and repair path, and make no claim of approval. Ordinary local tests still work without helpers. |
| `$coverage Add retry tests and open a PR.` The panel prerequisite is missing. | Check ship prerequisites before creating a delivery worktree or committing. Hold delivery, return available gap evidence, and explain how to restore the missing skill. |
