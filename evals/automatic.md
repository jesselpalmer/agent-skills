# Does the toolbox help when nobody names a skill?

An agent can have every skill and never use one, use the right one and still get the work wrong, or do well without any. So this keeps three questions apart:

1. **Available:** did the client list the skill?
2. **Used:** did the agent load it, when the request didn't mention it?
3. **Result:** was the finished work better, worse or the same?

A hosted session with the plugin on the account lists all 17 skills, checked on 2026-12-24. A small live pilot is the only evidence on the other two so far.

**Pilot, 2026-12-24:** `coverage-outbox`, two pairs, Claude Code 2.1.354 with `claude-opus-5-6` at high effort, in the [Skill evals workflow](https://github.com/jesselpalmer/codepail/actions/runs/51542686281) rather than a hosted session.

| Question | No skills | All 17 skills |
| --- | --- | --- |
| Was `coverage` available? | 0 of 2 | 2 of 2 |
| Was it loaded without being named? | 0 of 2 | 2 of 2 |
| Did the tests catch every seeded fault? | 0 of 2, 15 of 16 each | 0 of 2, 15 of 16 each |
| Median tokens, cached input included | 132,180 | 180,456 |
| Cost of both runs | $0.56 | $0.69 |

The result was **unchanged**: all four runs missed the same fault, a repeated receipt treated as a decline. Two pairs can't support a change, and a case where both sides miss the same thing can't tell them apart.

## What is compared

| | A, plain | B, automatic |
| --- | --- | --- |
| Condition | `plain` | `worktree`, this checkout's skills |
| Skills installed | None | All 17 |
| Request | The task | The same task, byte for byte |

Everything else is the same: client, model, effort, limits, project and scorer. Each run starts in a clean home folder, whose name doesn't mention Codepail. The order is shuffled from a fixed seed. Every run that was planned is counted, also when B loads nothing or the wrong skill.

The first case is [`coverage-outbox`](tasks/coverage-outbox): write tests for a small outbox. The tests are run against correct programs and 16 seeded faults. One fault, "acknowledged during the write, undone on error", repeats an earlier incident. The report shows it by name, because catching a known regression is no new evidence.

## Look before you spend

These need no model, key or network:

```sh
python3 evals/run_tasks.py run --preset automatic --max-usd 16 --out evals-out/auto-outbox-pilot
python3 evals/run_tasks.py examples --case coverage-outbox
python3 evals/run_tasks.py examples --case ordinary-heading
python3 evals/run_tasks.py doctor --provider claude
```

The first prints a plan with exactly 4 attempts, one A and one B in each of 2 repetitions, and starts nothing. `--preset automatic` stands for `--condition plain --condition worktree --invocation auto --toolbox full --goal better --seed 23 --repeat 2 --case coverage-outbox`. The case, goal, seed and repetitions can be changed. The rest can't, because it is what makes this comparison.

## Run it

This costs money. It needs Linux with bubblewrap and socat, `ANTHROPIC_API_KEY`, and a machine where Claude Code's sandbox can start inside ours. An Anthropic-hosted cloud session is no such machine. Commit first, choose a model and an effort, and keep both for every later run you want to put beside this one.

```sh
MODEL=claude-opus-5-6
EFFORT=high

# 1. Smoke check: at most 4 short calls and $4. It saves the proof that the next command needs.
python3 evals/run_tasks.py smoke --provider claude --model "$MODEL" --max-usd 4 \
  --out evals-out/readiness-claude.json --live

# 2. The pilot: at most 4 attempts, $16 and 20 minutes each.
python3 evals/run_tasks.py run --preset automatic --model "$MODEL" --effort "$EFFORT" --max-usd 16 \
  --readiness evals-out/readiness-claude.json --out evals-out/auto-outbox-pilot --live

# 3. Free: score the saved work again, and write the report from the new scores.
python3 evals/run_tasks.py replay evals-out/auto-outbox-pilot
python3 evals/run_tasks.py compare evals-out/auto-outbox-pilot --verify
```

Together that is at most $20. Claude Code stops each call by its own cost estimate, so a call can end slightly above its share. The $16 is split equally, $4 for each attempt. An attempt that runs out ends as an error and isn't repeated unless you add `--retry-errors`, which spends more.

The [Skill evals](../.github/workflows/evals.yml) workflow can do the same on GitHub, with its own smoke check first:

```sh
gh workflow run evals.yml -f suite=tasks -f automatic=true -f repeat=2 \
  -f model=claude-opus-5-6 -f effort=high -f max_usd=20
```

Its limit covers both parts: $4 for the smoke check and $16 for 4 attempts. The report and scores of a public repository can be downloaded by anyone signed in to GitHub. Transcripts aren't uploaded.

## Read the report

- **Full passes, won, lost, tied and incomplete** are the result. They come from the work alone. The scorer never sees which skills were loaded, and loading one earns nothing.
- **Skills** has what the client listed, the first action, whether the relevant skill was loaded at any time, and how the runs that did and didn't load it turned out. An unfinished run keeps what it was seen to load, and the rest is unknown. That split describes these runs. It doesn't measure an effect, because the agent chose.
- **Contaminated** means that a Codepail skill reached a run that shouldn't have had one. Don't read that pair as with and without.
- **Cost of each full pass** counts failed attempts and retries, and stays unknown unless every attempt's cost is known.

Two pairs are a pilot. They show whether everything works and roughly what a run costs. The [rule for a decision](README.md#read-a-result) needs 12 complete pairs and 4 net wins, and this comparison doesn't loosen it. Don't add runs from different experiments together. A tie or a loss is a finding too, so keep it.

`claude -p` with skill folders isn't a hosted session with a plugin. Names have no `codepail:` in front there, other skills on an account can crowd out descriptions, and a hosted session has other tools and instructions.

### After the pilot

1. `ordinary-heading` is a one-word edit that needs no skill. It shows what a full toolbox costs when it has nothing to add: run the preset with `--case ordinary-heading` and look at needless skills, helpers, tokens and time.
2. For a second case with other work, use [`reconcile-stale-tracker`](tasks/reconcile-tracker): reading and judging instead of writing tests.
3. To ask what the skill's text adds once it is loaded, run C, explicit, as its own experiment: `--condition plain --condition worktree --toolbox full` without `--preset`. Its default names the skill. Keep it out of A and B.

## Routing alone

`run_triggers.py` stops at the first tool call. It is cheaper, says nothing about results, and must not be added to the pairs above:

```sh
python3 evals/run_triggers.py --queries evals/cloud/probes.json --runs 3 --model claude-opus-5-6
```

That is 36 calls and one to check the sign-in. It has no dollar limit. It counts the expected skill, an accepted alternative, another skill, none and unknown, and needless picks on requests that call for no skill. The project it runs in is empty, so a request about files can end differently than in a real one.

[`cloud/probes.json`](cloud/probes.json) is public and for development. Before you change a description, write other requests, keep them out of this repository, and look at their results once. After that they are development requests too.

## Check hosted sessions

No supported interface starts a hosted session from here and hands back its record. So a person sends the requests, and a separate sheet holds what to look for:

```sh
python3 evals/cloud_check.py packet --out ../fieldnotes-check
```

- `project/` is a small app with real problems in it, a failing Linux job among them. Push only this, with every branch, to a new private repository.
- `requests.md` has the requests. Send each one in a new session, exactly as written. Don't mention Codepail, a skill or this check, and don't use the session where you set Codepail up.
- `evaluator/` has the expected skill and results, with yes, no and unobservable for each. It never goes into the repository. "Unobservable" is the right answer whenever the session doesn't show something.

Send at least the request about the Linux job, the one about `flush`, the one about unit and integration tests, and the Linux job once more. For A and B, send the same requests with the plugin turned off, and then on, each in new sessions with the same model and effort. Turn it back to how it was afterwards. If other account plugins or skills change in between, or the sessions differ in some other way, it is a compatibility observation and no comparison.

The plugin is this whole repository, so an installed copy holds the evals, answers included, and this repository is public. A hosted session could find them. For a scored check, use a case that was never published:

```sh
python3 evals/cloud_check.py check --cases ../private-cases
python3 evals/cloud_check.py packet --cases ../private-cases --case my-case --out ../my-check
python3 evals/cloud_check.py score --cases ../private-cases --case my-case --patch work.patch
```

`score` runs the returned tests isolated, with the same grader as everything else. A patch has no transcript. What it can't show, such as a push or which skill was loaded, stays unverified, and it never enters a report of `run_tasks.py`.

## Write it up

Fill this in with counts from one experiment and link its report. Leave a line blank rather than guess.

1. **Question.** Does adding 17 skills improve finished work when nobody names one?
2. **Setup.** Case, client, model, effort, commit, pairs, limits, and what differs between A and B.
3. **One failure.** What the tests missed in one run, and the program that got past them.
4. **Comparison.** Full passes of A and B, won, lost, tied and incomplete. Then, apart from that: listed, loaded first, loaded later, never loaded. Then time, tokens and cost.
5. **Limits.** One small task, a known regression, few pairs, a command-line client instead of a hosted session. If it was a tie or a loss, that is the headline.

To do it again after a model or a skill changes, run the same commands at the new commit with a new `--out`, and keep the old folder.
