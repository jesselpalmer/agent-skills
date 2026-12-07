---
name: coverage
description: Find gaps in automated test coverage, rank them by regression risk, and add or strengthen tests. Use for coverage audits, missing cases in a diff or feature, and requests to raise coverage. Bare invocation adds local tests. Questions and audit-only requests stay read-only.
metadata:
  workflow-version: "2"
---

# Improve Test Coverage

Honor the requested feature, diff, metric, budget, and stopping point. For bare `$coverage`, find and close the most consequential gaps in a coherent local change. For broad requests, state where you looked and why. Preserve existing work. This skill alone grants no permission to publish or merge.

For questions, plans, and audits, report findings without editing the checkout. Use existing evidence or run permitted checks in a disposable copy. For usage questions, just explain. Inspect commands and configuration before execution. Isolate untrusted code from credentials, live services, and user data.

## Find failures the suite would miss

1. Identify the revision and local changes in scope. Read the project’s test instructions, CI commands, coverage configuration, and nearby tests. For a diff, follow changed decisions into callers and existing tests outside the diff.
2. Establish a baseline with the relevant suite and existing coverage tooling where available. Record failures, skips, suite selection, and measurement scope. Check report freshness, omitted files, and whether all relevant suites contributed. Without reliable metrics, continue by tracing behavior and label the limits.
3. Compare expected behavior from contracts, callers, and documented regressions with what tests actually assert across layers. Look for missing branches, boundaries, error recovery, and side effects. A line can run while a regression goes undetected. For example, a retry test that checks only success could pass after a duplicate write.
4. Rank concrete failure scenarios by impact, likelihood, and strength of existing protection. Cite the code and nearest test, explain what could slip through, and name the assertion that would catch it. Separate confirmed gaps from uncertain requirements or incomplete evidence. Stop here for an audit.

## Close and verify gaps

- Add or strengthen tests in the existing framework. Choose the smallest layer that exercises the real decision, including integration boundaries where the risk depends on wiring. Control time, randomness, and external effects. Assert observable outcomes and relevant absence of side effects. Avoid duplicating protection or mocking away the behavior.
- Keep changes focused on tests and necessary fixtures. Preserve thresholds, exclusions, and existing assertions. If behavior contradicts a clear contract, demonstrate and report the defect. Keep a failing reproducer separate from passing changes unless requested. Fix production behavior only within scope. Flag ambiguous expectations instead of locking in accidental behavior.
- Confirm new cases are discovered and run. Where practical, demonstrate that a plausible regression fails the new assertion for the expected reason using an isolated copy or a known broken revision. Run focused tests and the relevant broader checks on the intended code. Distinguish baseline failures, new failures, and unverified cases.
- Repeat comparable measurements with the same suite selection, instrumentation, and file scope. Report the metric, denominator, before and after, and any requested target still unmet. Explain incomparable results. When numbers are unavailable or unchanged, identify the specific regressions now caught.
- Review the diff for incidental artifacts. Report tests changed, commands and outcomes, blockers, and the highest remaining risks. If no meaningful gap is supported, explain the evidence and leave the suite alone.
