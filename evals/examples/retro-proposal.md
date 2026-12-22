# From an incident to a decision

> [!NOTE]
> This example is synthetic. The incident and the comparison's numbers are invented to show the shape of the work. No agent produced them. Only the two scripted results marked **runnable** are real, and they test the scorer, not a skill.

`retro` ends with proposals like this one. It never files, runs or applies them. A maintainer who agrees picks one up by hand.

## What `retro` proposes

- **Observed.** A notebook app showed "Saved" and then lost the last edit after a crash. The run had added tests for saving, and they all passed.
- **Evidence.** The added tests compared the notebook before and after a save. None looked at it during one.
- **Likely cause.** The tests checked the final state only. This is an inference, because the run doesn't show why.
- **Responsible skill.** `coverage` at the revision this chat loaded. Its section "Close and verify gaps" already says to observe the state handed to the persistence callback.
- **Coverage.** Already addressed. No new rule is justified.
- **Hypothesis.** The rule is worth its place in the text that always loads. Moving its details to a file that loads on request would let this kind of bug through more often.
- **Minimal task.** An outbox that must store a receipt before it shows one, with seeded faults in that order.
- **Expected result.** The added tests fail when the receipt is visible before the write finishes.
- **Contrasting case.** A ledger that never waits for a write. The rule should make no difference there.
- **Scoring.** Seeded faults caught, counted only when the tests pass on every correct version.
- **Protection that must survive.** The instruction to observe state at each commit boundary and recover with a fresh instance.
- **What would reverse this.** The shorter text catches the same faults, with no pair lost, over enough runs.
- **Status.** Unrun.

## The baseline failure

A suite that checks only the final state misses the fault. **Runnable**, offline:

```sh
python3 evals/run_tasks.py examples --case coverage-outbox
```

`final_state_only` catches 15 of 16 faults and misses the one from the incident. `watches_the_write` catches all 16. That shows the task can tell the two apart, which it has to do before any agent runs it.

## The comparison

The change under test already exists as a variant, so no skill had to be edited:

```sh
python3 evals/run_tasks.py run --case coverage-outbox --case coverage-ledger \
  --condition worktree --condition variant:coverage-refs \
  --goal cheaper --repeat 6 --out evals-out/coverage-refs
```

That prints the plan. With `--live` it would start 24 runs. Suppose they came back like this. **Everything in this table is invented:**

| | worktree | variant:coverage-refs |
| --- | --- | --- |
| Outbox, faults caught | 16, 16, 15, 16, 16, 16 | 16, 14, 15, 16, 14, 16 |
| Ledger, faults caught | 9 in every run | 9 in every run |
| Pairs | | 0 won, 10 tied, 2 lost |
| Median tokens, cached input included | 410,000 | 402,000 |

## The decision

**Reject the variant and keep the rule.** The threshold for a cheaper candidate, fixed before the runs, allows no lost pair, and this one lost two and saved 2% of the tokens. The hypothesis held on these runs. Twelve pairs on two tasks say nothing general about other code.

The other outcomes would have been:

- **Change** the default if no pair was lost and the work fell by at least the threshold.
- **Modify** the pointer and test again if the losing runs show that nobody opened the file.
- **Stop** if the runs could not finish, and report the comparison as pending.
