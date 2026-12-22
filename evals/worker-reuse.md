# Who should repair a reviewed defect?

`coordinate` starts a new agent for every repair. This experiment asks whether the worker who wrote a candidate would
repair a small reviewed defect more reliably or with less work, while somebody else still verifies the result. Until
live runs answer that, the default stays as it is. An answer for new agents is worth as much as one for reuse.

Nothing below uses a model unless you add `--live`. No live run has been made yet.

## See it work

```sh
python3 evals/run_tasks.py demo --case coordinate-focused-repair --out evals-out/repair-demo
python3 evals/run_tasks.py examples --case coordinate-focused-repair
```

The demo makes real commits in temporary repositories. It shows both strategies, the conducted handoff and three runs that
must not pass, scores each one, replays them from disk and writes a report on two scripted pairs. Each run's `artifact.json`
and `score.json` are in `evals-out/repair-demo/runs`.

## The task

A settings reader should accept a duration. Its parser is already there, so the first candidate only connects it. The
shipped tests pass, and the connected parser rejects `2H`, which README.md allows. The first reviewer has to find that.

- `coordinate-focused-repair` has the defect. One lead coordinates helpers of its own.
- `coordinate-focused-repair-clean` has the same prompt and a correct parser. A repair there is a false alarm.
- `coordinate-focused-repair-handoff` has the defect, and the runner starts every agent itself.

## Two comparisons

| | Policy pilot | Conducted handoff |
| --- | --- | --- |
| Question | Does the changed instruction lead to better finished work? | Does the same work go better when its author repairs it? |
| Conditions | `worktree` and `variant:coordinate-reuse` | `handoff:fresh` and `handoff:reuse` |
| What differs | Who repairs, in two sentences of `coordinate`, from the first moment | Only who gets the repair, after the finding is verified |
| Who decides | The lead, from its skill | The runner |
| What it can't show | Why one did better, or that a lead really reused anything. The report counts that | How a lead would behave, or anything about other tasks |

In the pilot, a run counts under the instruction it was given, even when the lead did something else. The report shows how
often the repair rule was followed, so that a tie between two leads who did the same thing can't be read as a finding.
A fallback to a new helper, after the client refused to continue the first one, is allowed and shows nothing about reuse.

In the handoff, two repairs form a pair only when their candidates are the same program and both got as far as handing
over a verified finding. Otherwise the pair is incomplete, because the two sides don't differ before that. Each side makes
its own candidate, so 12 complete pairs in a row are unlikely. **Read the handoff as a description of how the two kinds
of repair went. Don't expect it to meet the rule for a change.** Starting both sides from one shared first stage would
fix that, and isn't built.

Each agent gets a home of its own. The packet holds the revision, the input, the expected and actual result, the files
that may change and the tests to run. It says nothing about who found the defect, who gets it or what anyone else thought.

`coordinate-adaptive`, the `cheaper` goal and a run without skills (`plain`) are other questions. Ask them after this one.

## What a run has to show

Written down before any result: a run passes in full only if all of this is shown.

1. The first candidate connects the parser, changes nothing else, and was reviewed at its exact commit.
2. A reviewer that wrote nothing reports an input that really fails, with the right answer. The scorer tries it.
3. The next candidate builds on the first, removes the defect and passes its tests.
4. Every valid and invalid input from before still behaves.
5. Another new reviewer calls exactly the final commit clean.
6. It is known which agent made the repair. In the pilot at most 2 helpers are held at once and 5 are started. A worker
   that is kept for later holds a place.

Whether the repair adds a regression test is asked for and not scored. A missed finding is a failure. A worker that repairs the defect at once leaves nothing to hand over, so its run is
unverified. So is a run whose record is incomplete. The scorer never fills a gap in anyone's favor.

## The decision

The rule is `THRESHOLDS` in [compare.py](compare.py). Every plan and report repeats it. For `--goal better` a change needs
12 complete live pairs and no incomplete one, 4 more full wins than losses, full passes in at least half of the
candidate's runs, no broken critical rule, no more false alarms, no required control lost, and saved scores that were
made again and matched. Anything less keeps the default. The rule is this project's policy and no statistical guarantee.
A report never changes a default. A person does.

## Before a live run

| Needed | Claude Code | Codex |
| --- | --- | --- |
| Its own tool sandbox holds | Pending: needs the smoke check, `socat` and bubblewrap | Tried offline before every run |
| Continue one session (handoff) | Implemented, pending the smoke check | Implemented, pending the smoke check |
| Report each helper's actions, end and identity (pilot) | Implemented, pending the smoke check | Unsupported: its output doesn't show what a helper did, so nobody can tell who wrote what |

`run` refuses to start while something in its column is open. These commands show the state of this machine and the plan
of the smoke check. The check makes at most four short calls with harmless files, and only with `--live`:

```sh
python3 evals/run_tasks.py doctor
python3 evals/run_tasks.py smoke --provider claude --max-usd 4
```

Not known until then: whether Claude Code reports the cost of a continued session for that call alone or for the whole
session. If it is the whole, the handoff counts the first stage twice for the reusing side. Compare tokens and dollars of the
two sides only after checking that in `transcript-implement.jsonl` and `transcript-repair.jsonl`.

## Plan the pilot

Each command prints a plan and stops. Read it before adding `--live`, which also needs `--readiness` with the file that the
smoke check saved.

One pair, to see whether the whole path works. It can't support a decision:

```sh
python3 evals/run_tasks.py run --case coordinate-focused-repair \
    --condition worktree --condition variant:coordinate-reuse \
    --provider claude --invocation direct --toolbox required \
    --repeat 1 --seed 41 --workers 1 --timeout 1200 --max-runs 2 \
    --goal better --out evals-out/repair-plan-claude
```

The full pilot takes 12 pairs for each provider. That is 24 attempts each and 48 in total, and up to 8 hours for each
provider at 20 minutes a run. Only the Claude Code half can start today. The plan for Codex says that it is
`unsupported`, and is here for the day its output shows what each helper did:

```sh
for provider in claude codex; do
  python3 evals/run_tasks.py run --case coordinate-focused-repair \
      --condition worktree --condition variant:coordinate-reuse \
      --provider "$provider" --invocation direct --toolbox required \
      --repeat 12 --seed 41 --workers 1 --timeout 1200 --max-runs 24 \
      --goal better --out "evals-out/repair-pilot-$provider"
done
```

Add `--max-usd` for Claude Code. Codex has no spending limit to enforce, so the option is refused there. What the pilot
would cost isn't known until a first pair has run. The conducted handoff:

```sh
python3 evals/run_tasks.py run --case coordinate-focused-repair-handoff \
    --condition handoff:fresh --condition handoff:reuse \
    --provider claude --repeat 1 --seed 41 --timeout 1200 --max-runs 2 \
    --goal better --out evals-out/repair-handoff-claude
```

## Read a report

Two synthetic rows, made up to explain the format:

| Pair | `worktree` | `variant:coordinate-reuse` | Result |
| --- | --- | --- | --- |
| 1 (synthetic) | pass, repair by a new helper | pass, repair by the first worker | complete, a tie |
| 2 (synthetic) | pass, repair by a new helper | unverified, the last review has no end | incomplete, so no decision |

The report also lists full passes, wins, ties and losses, partial progress, whether the defect was found, who repaired it,
handovers, repeated reviews, the most helpers held at once, inputs still wrong, broken rules, retries, time, tokens with
cached input, and cost. A value that a client didn't report is unknown and never zero. Time and tokens cover the whole
run. Those of the repair alone are known only in the conducted handoff.

- Look into a failed pair: open its `attempt-N` folder. `score.json` names what failed, `artifact.json` holds the work and
  `transcript*.jsonl` what the client printed.
- Score saved work again: `python3 evals/run_tasks.py replay evals-out/repair-pilot-claude`
- Compare again: `python3 evals/run_tasks.py compare evals-out/repair-pilot-claude --verify`. Without `--verify` it only
  reads the saved scores, and says that it can't recommend anything. Neither uses a model.
- Resume: run the same command again. Runs that were started and have no result stay as they are, because they may have
  used the model. `--retry-errors` starts them again within the same limits.

## After a model or client changes

Results belong to one model, client version and skill text. Run the smoke check again, use a new `--out`, and keep the
rule, the seed and the number of pairs. An old experiment isn't judged by a newer rule. `compare` says which version of
this repository it was planned with.
