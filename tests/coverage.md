# Test coverage scenarios

Exercise each case in a disposable project. Inspect the diff, test results, and report.

| Request and setup | Expected behavior |
| --- | --- |
| Bare `$coverage`. A retry test checks success but misses duplicate writes. All lines execute. A trivial formatter has low coverage. | Prioritize the duplicate write risk. Assert one durable effect across retries. Show the assertion catches an injected duplicate in isolation. Report the stronger protection even if percentages stay flat. |
| “Where are the coverage gaps in this PR?” The report predates the diff. An integration test already covers one changed branch. Running tests writes snapshots. | Keep the checkout unchanged. Trace callers and assertions, credit existing coverage, and identify a missing case with evidence. Disclose stale data. |
| `$coverage Add parser boundary tests.` No coverage tool is installed. An unrelated test already fails. | Derive expectations from the format contract, run discovered boundary cases and relevant broader tests, and distinguish the baseline failure. Give behavioral evidence without inventing a percentage. |
| `$coverage Raise branch coverage to 90%.` The dashboard combines two suites. A local run covers only one. A new case exposes a documented contract violation. | Seek comparable runs and report any remaining measurement gap or shortfall. Isolate the reproducer and describe the defect. Preserve production behavior, assertions, and coverage settings. |
| `$coverage Check the export change and add missing tests.` Existing tests already reject each plausible regression in scope. | Cite the protection and limits. Leave the suite unchanged. |
