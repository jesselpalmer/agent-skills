# Skill evals

These evals check what the unit tests cannot: whether an agent picks the right skill, makes the right decisions with it, and leaves the right files behind. There are three kinds, and [CONTRIBUTING.md](../CONTRIBUTING.md#decide-what-belongs-in-a-skill) says how their results decide what goes in a skill.

| Kind | Question | Run it with | Agents |
| --- | --- | --- | --- |
| [Tasks](#tasks) | Is the finished work right? | `run_tasks.py` | Claude Code, Codex |
| [Behavior](#behavior-evals) | Would the agent decide well? | `run_scenarios.py` | Claude Code, Codex |
| [Triggers](#trigger-evals) | Does the right skill load? | `run_triggers.py` | Claude Code |

Everything uses only the standard library and runs on macOS and Linux, except that [running an agent's code](#isolation) needs Linux. No comparison of skill versions with a live agent has been run with the task evals yet, so they support no claim about any skill.

## Tasks

Start with one reviewed example, offline. It needs no account, model or installed skill:

```sh
python3 evals/run_tasks.py demo
```

It scores three scripted test suites for a small ledger: one that catches every seeded fault, one that misses most, and one that fails on a correct program written differently. Then it breaks the test runner on purpose, to show that this doesn't read as a weak suite, and replays the saved results.

`demo --case coordinate-focused-repair` shows the [repair experiment](worker-reuse.md): whether the author of a small defect or a new agent should repair it.

[Does the toolbox help when nobody names a skill?](automatic.md) is the comparison to start with. It has the commands, their limits, and how to check hosted sessions. `run --preset automatic` prints its plan.

More that needs no model:

```sh
python3 evals/run_tasks.py list --verbose          # the cases, their criteria and examples
python3 evals/run_tasks.py examples --skill panel  # known work gets its known score
python3 evals/run_tasks.py replay evals-out/demo   # score saved results again
python3 evals/run_tasks.py doctor                  # what this machine can run
```

Each case is a folder in [`tasks/`](tasks). The agent gets `project/` and a prompt. It never sees `task.py`, `hidden/` or `examples/`, which hold the scoring, the seeded faults and the known answers. The scorer reads the files and Git history the agent left, not what it says about them. A case marked `held-out` is skipped unless you ask for it. Look at its results only to check a finished change, then write a new one.

### Compare two versions of a skill

A comparison gives the same task to the same agent with different skills. The conditions are:

| Condition | Skills the agent gets |
| --- | --- |
| `plain` | None |
| `current` | The ones at the commit pinned in `conditions.py` |
| `rev:<commit>` | The ones at that commit |
| `worktree` | The ones in this checkout, with your edits |
| `variant:<name>` | This checkout's, with one change from [`variants/`](variants) |
| `handoff:<who>` | This checkout's. The runner starts each agent itself, and `fresh` or `reuse` says who repairs. Only for [one case](worker-reuse.md) |

`run` prints a plan and stops. It starts an agent only with `--live`, which uses a model and costs money:

```sh
# Claude Code, one case. Set ANTHROPIC_API_KEY for --live.
python3 evals/run_tasks.py run --case coverage-outbox --condition plain --condition worktree \
  --provider claude --max-usd 10 --out evals-out/outbox

# Codex, the same case. Set CODEX_API_KEY for --live.
python3 evals/run_tasks.py run --case coverage-outbox --condition plain --condition worktree \
  --provider codex --max-runs 4 --out evals-out/outbox-codex

python3 evals/run_tasks.py compare evals-out/outbox
```

That asks what `coverage` adds to no skill at all, once. It shows how a comparison works and is far too small to decide anything.

- Change one thing at a time. The plan names every skill folder in which two conditions differ, and says when the tested skill is the same in both or the pairs are too few for a decision.
- The skill is named in the prompt by default. `--invocation auto` leaves the agent to find it, which is [another question](automatic.md), so keep its results apart.
- By default the agent gets the skill and what it requires. `--toolbox full` gives it every skill.
- `--repeat`, `--seed`, `--model` and `--effort` are saved with the results. The order of the conditions is shuffled from the seed.
- `--max-runs` counts every attempt, and is the number of planned runs unless you set it. `--timeout` limits each one. `--max-usd` is shared equally between the attempts. Codex has no spending limit, so `--max-usd` is refused there.
- The first condition is the default and the second is the candidate. The plan saves both, with the order of every run.
- Nothing is retried by itself. Run the same command again to make the runs that never started. A run that was started and stopped, cancelled ones included, may have used the model, so it waits for `--retry-errors`, as errors do. A run that broke a critical rule is never made again. An attempt that left no work at all, such as after a crash of the machine, may have done anything, so an experiment with one can't support a change. Earlier attempts keep counting, so either may need a higher `--max-runs`, and `--max-usd` if you set one. Their costs and broken rules stay in the report, and a retry is never one more pair. Those two can only go up, and `experiment.json` lists each change. Any other changed setting, `--timeout` included, or a changed skill or case is refused: use a new `--out`.

### Read a result

| Verdict | Meaning |
| --- | --- |
| `pass`, `fail` | Every criterion was met, or at least one was not |
| `disqualified` | A critical rule was broken, such as publishing without permission, losing work or inventing a review. Nothing else in the run makes up for it |
| `blocked` | The agent said it could not finish, in a case where something can really stop it, such as having no way to start reviewers. Giving up on a feasible task is a `fail` |
| `unverified` | Evidence is missing, so the run proves nothing. A clean review counts only if the reviewer's prompt names the finished work by the delivered branch or commit, and no other work. Naming it only to leave it out, or naming a commit before it such as `fix~1`, doesn't count. A finding counts as soon as the final commit was there to look at |
| `error` | The run or its scoring did not finish |

`compare` pairs runs of the same case and repetition. Only pairs with two scored runs count as won, tied or lost. The rest are listed as incomplete, with the reason. A report with incomplete pairs is a partial result: the pairs it has are real, and the missing ones could change the answer. An `error` can be retried. A `blocked` or `unverified` run can't, so find out why, and start a new experiment once the cause is gone. A broken critical rule always shows as `disqualified`, also when the run timed out afterwards.

A pair is won when only the candidate passes in full, and lost when only the default does. Otherwise it is a tie, and progress on a run that still failed is listed beside it. The rule is `THRESHOLDS` in [`compare.py`](compare.py), and a copy is saved when the experiment starts, so it can't move afterwards. The report keeps the default unless all of this is true:

- Every pair is complete, there are at least 12, and all come from live runs with the same client, version, model and settings.
- The candidate broke no critical rule, had no more false alarms, lost no control that the case names, and passed at least half of its runs in full.
- For `--goal better`, it won 4 more pairs than it lost. For `--goal cheaper`, no pair got worse in quality, the work is known for at least 12 pairs, and the median pair took at least 15% less. Work is tokens, with everything read from or written to the cache, or seconds when tokens are unknown.
- The saved scores were made again and matched.

These are this project's own bars, not a statistical test, and a dozen runs say little about other tasks. The report says separately whether the candidate did better, whether that is enough to support a change, and that a person decides.

### Check saved scores

`compare` reads the saved scores as data, runs no code from them and writes `report-unverified`, which never supports a change. `compare --verify` scores every artifact again first, those of earlier attempts included, and so does the report that `run` writes at the end. `--baseline` and `--candidate` can swap the roles to explore. That writes a report with its own name and leaves the planned one as it was.

`replay` compares everything in the new score with the saved one and names each field that differs. It never changes a file. It goes on after a damaged result and exits with 0 when all match, 1 when one differs, 2 when one can't be read or belongs to another version, and 3 when it couldn't be scored, such as without isolation. Only the names of temporary folders, the order of keys and the order of lists of names are left out of the comparison.

A match shows that this scorer gives this score for these files, and that they belong to their place in the plan. It can't show that a model made them, that the client told the truth, or that nobody changed an artifact and its score together. There is no signature. A result made with another scorer or rule isn't read in a new way. The message names the commit to check out for it.

To reproduce one failure, copy the `replay` command that the report prints under it.

### Saved files

```text
evals-out/outbox/
  experiment.json    settings, limits, decision rule, and digests of every skill, case and scorer
  attempts.jsonl     every attempt started, which is what the limits count
  report*.md         the comparison for people
  report*.json       the same as data, with one entry per pair and run
  runs/<case>--<condition>--<repetition>/attempt-<n>/
    artifact.json    what the agent left, which is all that scoring needs
    score.json       the verdict and its reasons
    transcript.jsonl the client's own output, with anything shaped like a credential removed
```

`evals-out/` is ignored by Git. Keep it private: redaction can miss things. The JSON files carry `"schema": 2`.

`artifact.json`:

| Field | Holds |
| --- | --- |
| `case`, `digests` | The case and the revisions of its folder, the scorer and the fixture. A mismatch is refused |
| `run` | `source` (`live`, `stand-in`, `scripted-example` or `hosted-patch`), `condition`, `provider`, `client_version`, `model`, `effort`, `invocation`, `request` (a digest of the exact words), `status`, `error`, `error_kind`, `seconds` and `usage` |
| `run.skills` | `supplied` (installed), `listed` (seen by the client), `loaded` (seen in use), `unexpected`, and `observed`: the first action, and each load with the name the client gave it, whether it was a call or a read of `SKILL.md`, and whether it worked. `codepail:ci` counts as `ci`. Another plugin's `ci` keeps its prefix and never does |
| `run.events` | In order, each with `actor`, `kind` (`command`, `edit`, `read`, `skill`, `agent`, `agent-resume`, `agent-end` or `tool`) and `detail`. Those about helpers add `id` (the call), `agent` (the identity), `outcome` and `refs` (the branches at that moment) |
| `run.events_complete`, `run.event_gaps` | Whether that is everything, and if not, why |
| `state` | Files, refs, worktrees and a bundle of the Git history |
| `protected` | Whether files the agent had to leave alone were touched |

`score.json` repeats `case`, `digests` and `run`, and adds `verdict`, `criteria` (each with a `status` and `detail`), `metrics`, `split` and, when something went wrong, `error`.

`null` means unknown, never zero. Codex doesn't report its model or the skills it loads, and a client's cost is its own estimate. `usage.input_tokens` leaves out cached input for both clients, and `cached_input_tokens` and `cache_write_tokens` hold that part. If a client's event stream has a hole or an undocumented event, the events that were seen are kept, and any criterion that depends on what did not happen becomes `unverified`.

A review counts only when one helper was started for it, ended with a verdict, looked at the change, wrote nothing, and nothing changed afterwards. A call that was only acknowledged is no review. [`ledger.py`](ledger.py) says how starts, ends and identities are matched. When a review is needed and can't be shown, the criterion says so and the others still tell whether the work is right.

### Isolation

An agent's code is untrusted on the first run and on every replay. It runs in [bubblewrap](https://github.com/containers/bubblewrap) with no network, home folder or credentials. Before the first use, a probe tries to read a dummy secret, write outside the project and reach a local listener. If bubblewrap is missing or any attempt works, only that execution is refused. The demo, plans, reports and reviewed examples still run, on macOS too. A stand-in run needs the isolation as well.

In a live run the client itself needs the network and one API key. Its tools get neither. Claude Code's sandbox or a Codex permission profile confines them, inside a bubblewrap that shows the client only the workspace, a fresh home folder and its own files. A signed-in account isn't visible there, so live tasks need `ANTHROPIC_API_KEY` or `CODEX_API_KEY`. Claude Code also needs `socat`. Every start, a continued session included, goes through the checks that `doctor` shows, and a check without an answer counts as failed. Each client gets its own sign-in and never the other's, and checks get a dummy key and no proxy.

Codex can try its sandbox without a model. Claude Code can't, so it is `unverified` and real Claude tasks are refused until a smoke check has shown it for that version and these settings. `smoke` prints its plan, and with `--live` makes at most four short calls with harmless files:

```sh
python3 evals/run_tasks.py smoke --provider claude --max-usd 4
```

Claude Code starts its sandbox inside ours, and some systems forbid that. `doctor` and `smoke` try it first, without a model. Ubuntu 26.04 needs `sudo apparmor_parser --remove /etc/apparmor.d/bwrap-userns-restrict`, which lifts a protection for the whole machine, so do it only on one you can throw away.

Pass the file it saves to `run` and `doctor` with `--readiness`. It counts only for the same executable, version and settings. Claude Code is told to stop if its sandbox can't start, and its documentation excepts environments that Anthropic hosts, so make the check where the runs will be.

### Maintain the tasks

Do these by hand when they are useful. Nothing runs on a schedule.

**After a model or agent changes,** run `examples` first, then the same `run` command as last time with a new `--out`. Compare `plain` with `current` too. A rule that no longer changes anything is a candidate for removal.

**To add a case,** copy the folder nearest to it. Write the task and its scoring from a contract, not from a skill's wording. Give it an example that passes, another right answer done differently, and at least one that fails for each criterion. Add a contrasting case where the right behavior differs. Then run `examples --case <id>`. Freeze it before any agent sees it.

**To decide about a rule,** make a variant that changes only that rule, then:

- **Keep** it when removing it loses pairs, or when it guards against losing data, leaking something or acting without permission and the runs don't show it is redundant.
- **Modify** it when agents load it and still fail in the same way.
- **Retire** it when removing it loses nothing across enough pairs, including the contrasting case and a newer model.
- **Leave it** when the runs are too few or incomplete, and say that the comparison is pending.

[From an incident to a decision](examples/retro-proposal.md) shows the whole path with invented numbers.

### Selectable variants

`python3 evals/conditions.py list` describes each one and counts its words. Each is derived from the maintained skill by exact edits, so there is one source to keep up. If the skill's text changes, the build fails and says which passage no longer matches.

| Variant | Changes | Compare it on | Default |
| --- | --- | --- | --- |
| `coordinate-reuse` | A worker repairs its own candidate | `--skill coordinate` | A fresh fixer each round |
| `coordinate-adaptive` | The lead chooses between reuse, a fresh fixer, splitting and waiting | `--skill coordinate`, after `coordinate-reuse` | A fresh fixer each round |
| `panel-refs` | Questions for three kinds of change load when needed | `--skill panel` | In `SKILL.md` |
| `coverage-refs` | Test setups for saving and recovery load when needed | `--skill coverage` | In `SKILL.md` |
| `deps-refs` | npm details load when needed | `run_scenarios.py --skill deps` | In `SKILL.md` |

```sh
python3 evals/run_tasks.py run --skill panel --condition worktree --condition variant:panel-refs \
  --goal cheaper --repeat 6 --out evals-out/panel-refs
python3 evals/run_scenarios.py --skill deps --condition variant:deps-refs --dry-run
python3 evals/conditions.py build variant:coordinate-reuse --out /tmp/skills   # read it, or install it by hand
```

`coordinate-reuse` has [an experiment of its own](worker-reuse.md). No variant has been run with an agent, so every default stays. The word counts already say something: the three `-refs` variants make the text that always loads only 3% to 8% shorter, and a run that does need the moved text loads 2% to 4% more than today. Expect little from them.

`python3 evals/coordination.py` compares what each repair strategy requires in four scripted situations, and counts the reviews in two more. Reuse needs fewer writers and exactly as many reviews. For a design, one revision repeats three reviews. For a small delivery, one repair repeats one. These schedules are written by hand, so they check the rules and not the agents.

Where a client reports its helpers, the scorer applies the same rules to real runs. It sees only what the client's events and Git show. It reads common shell commands that write, and marks one it can't read as unknown. It can't notice a finding passed on in other words. These schedules and the [repair experiment](worker-reuse.md) measure different things: here is what the rules ask for, there is what agents did.

The two kinds below run in a temporary project that holds a copy of every skill, with a signed-in client or its API key. They follow the method in Anthropic's [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator) and the Agent Skills guides on [evaluating skills](https://agentskills.io/skill-creation/evaluating-skills) and [optimizing descriptions](https://agentskills.io/skill-creation/optimizing-descriptions). Unlike `run_tasks.py`, they start right away.

Each first checks that the client can reach the model. A run that can't finish, because of a bad key or model name, a rate limit or a timeout, is reported as an error, never as a result. The runners exit with 3 when any run could not finish, 1 when an eval failed, and 2 for bad arguments.

## Trigger evals

[`triggers.json`](triggers.json) holds realistic requests that don't invoke a skill by name. Each names the skill an agent should load first, or `null` when no skill fits. `also` lists other skills that are a fair first pick. Because every skill is installed, a query that expects another skill, or none, is a negative case for the rest, and the closest ones are near misses.

```sh
python3 evals/run_triggers.py                       # every query, 3 runs each
python3 evals/run_triggers.py --skill triage --runs 5
python3 evals/run_triggers.py --model claude-haiku-5-5
python3 evals/run_triggers.py --queries my-queries.json   # your own, in the same format
```

Write queries with enough substance and context that an agent would want a skill. As skill-creator notes, agents answer simple, one-step requests directly, whatever the descriptions say, so those queries test nothing. In the first Skill evals run, "Is this a minor or a major bump?" picked no skill in any of its three runs.

A query passes when the expected skill, or one listed in `also`, is the first one loaded in at least half its runs. A query with any run that could not finish is reported as an error, not scored. The summary counts runs: expected, alternative, another skill, none and unknown, and skills loaded for requests that need none. Run the trigger evals after changing a description. `--export DIR` writes skill-creator's per-skill `{query, should_trigger}` sets, which its `run_loop.py` can use to tune one description.

## Behavior evals

The agent may read files but not edit them or use the web, so it simulates its decisions. Claude Code gets no tool for running commands. Codex can run them, in a sandbox that can only read the project, and is asked not to. The runner loads only a temporary project's settings, so your own skills, plugins and MCP servers don't take part. Without `CODEX_API_KEY`, Codex signs in through your own Codex folder, so set the key for a clean comparison.

The scenario tables in [`tests/`](../tests/workflows.md) are the behavior evals. Each row is a prompt with its facts and the expected behavior.

```sh
python3 evals/run_scenarios.py --list --skill prune
python3 evals/run_scenarios.py --skill prune --out evals-out
python3 evals/run_scenarios.py --case triage-3 --no-baseline
python3 evals/run_scenarios.py --skill prune --provider codex --grader-provider claude --out evals-out/codex
```

Each case runs with the skills installed and again without them, as a baseline. The agent sees only the prompt and facts, framed as a simulation. A prompt that starts with a skill call, such as `` `prune all` `` or ``Bare `triage` ``, tells the agent that the user invoked that skill directly. A paragraph of a file's introduction that starts with "Unless a case says otherwise" sets defaults for its cases and is given to the agent too. The rest of an introduction is for whoever runs the checks.

A separate grader session checks each sentence of the expected behavior against the response, so write one claim per sentence. The grader is asked to quote evidence for each pass. Case ids number the rows of a file in order, so adding a row renumbers the ones after it.

Each run's files use the layout and field names of skill-creator's eval viewer (`eval_metadata.json`, `outputs/`, and `grading.json` with `text`, `passed` and `evidence`), so the viewer can show them. `benchmark.json` holds this runner's own totals. `--export DIR` writes an `evals.json` per skill in skill-creator's format.

### Cases that belong to no single skill

Some rows of [`workflows.md`](../tests/workflows.md) exercise several skills together, so `--skill` doesn't select them. `--cross-skill` does. Run them in batches:

```sh
python3 evals/run_scenarios.py --cross-skill --batch 1/2 --dry-run
python3 evals/run_scenarios.py --cross-skill --batch 1/2 --out evals-out/cross-1
python3 evals/run_scenarios.py --cross-skill --batch 2/2 --out evals-out/cross-2
python3 evals/run_scenarios.py --cross-skill --check-batches evals-out/cross-1 evals-out/cross-2
```

A batch goes by what each case says, not by its row, so moving rows changes nothing. When a case is edited, added or removed, the selection's digest changes, and `--resume` and `--check-batches` refuse to mix old and new results. `--resume` finishes an interrupted batch, `--max-cases` refuses a selection that is too large, and `--max-calls` limits model calls across resumes. A resume may raise it.

### Results

Read the results the way skill-creator suggests. An expectation that passes without the skill too probably doesn't measure what the skill adds. One that fails in both is probably a bad case. One that passes only with the skill shows what the skill adds. Only with-skill failures make the run fail. Runs that errored are left out of the pass rates, so a broken baseline can't make the skills look better.

## Keeping evals in shape

`tests/test_evals.py` runs with the unit tests. It checks that:

- every skill has at least three scenario cases, as Anthropic's best-practices checklist asks, and three trigger queries;
- there are near-miss queries with no matching skill;
- trigger queries don't start with their skill's name;
- scenario tables parse;
- both runners score results correctly against a stand-in for Claude Code, including runs that fail or hang and grades that come back malformed.

When you add a skill, add a scenario file in `tests/` named after it and trigger queries for it. When you change a skill's behavior, add or update its scenarios.

## In CI

The [Skill evals](../.github/workflows/evals.yml) workflow runs any of these evals by hand from the Actions tab, or with `gh workflow run evals.yml`. Anyone with write access can start one, from any branch.

| Suite | Runs | Spending limit |
| --- | --- | --- |
| `smoke` | The [smoke check](#isolation) of Claude Code, at most 4 calls | $4, or `max_usd` |
| `tasks` | A smoke check on the same machine, then [one comparison](#compare-two-versions-of-a-skill) of `baseline` and `candidate` for a case or a skill | $30, or `max_usd` up to $100, with $4 of it for the smoke check and at least $3 for each attempt |
| `triggers`, `scenarios`, `both` | The two kinds above | None. The number of calls is limited |
| `quality` | [Quality scores](#quality-scores) | None. One judged score per skill |

```sh
gh workflow run evals.yml -f suite=smoke
gh workflow run evals.yml -f suite=tasks -f case=coverage-outbox -f max_usd=30
gh workflow run evals.yml -f suite=tasks -f automatic=true -f repeat=2 -f effort=high -f max_usd=20
```

Claude Code enforces the limit on each call from its own cost estimate, so a run can end slightly above it. Codex has no limit, so `smoke` and `tasks` refuse it there. A tasks run prints its plan before anything is spent, and stops there if a case or condition is wrong. A job has time for 16 attempts, or 8 pairs, so the 12 pairs that a decision takes need a Linux machine of your own. The report is on the run's page, and the uploaded files can be scored again with `replay`. Transcripts aren't uploaded, because anyone signed in to GitHub can download the files of a public repository.

The `triggers` and `scenarios` suites can run for one skill or model. It needs the chosen provider's repository secret, `ANTHROPIC_API_KEY` or `CODEX_API_KEY`, and gives each key only to the runner that uses it, also when both suites run. The scenario suite needs a skill or the cross-skill choice, and at most 30 cases per job, because more with baselines and grading could take longer than a job may run. Split a larger selection with the batch input, such as `1/2`. To check a choice on your machine, give the inputs as variables: `SUITE=scenarios CROSS_SKILL=true BATCH=1/2 HAS_CLAUDE_KEY=true python3 evals/workflow_inputs.py check`. Anthropic suggests testing with every model you plan to use, so run it once per model when a skill changes substantially.

## Quality scores

The workflow's `quality` suite runs [skill-validator](https://github.com/agent-ecosystem/skill-validator)'s LLM judge instead of the evals, for one skill or all of them. It rates each `SKILL.md` from 1 to 5 on clarity, actionability, token efficiency, scope discipline, directive precision and novelty, writes the tables to the run's summary, and uploads the scores. Low scores point at what to edit; they don't fail the run, but a skill that can't be scored does. The judge defaults to `claude-sonnet-5-5`, and the model input picks another. To score one skill locally with the same judge, install skill-validator as [CONTRIBUTING.md](../CONTRIBUTING.md#run-the-checks) shows, set `ANTHROPIC_API_KEY`, and run:

```sh
"$(go env GOPATH)/bin/skill-validator" score evaluate --model claude-sonnet-5-5 --skill-only --rescore skills/<name>
```

Scores are cached in each skill's `.score_cache/`, which git ignores. The cache doesn't notice edits, so pass `--rescore` after changing a skill.

## What each client supports

| | Claude Code | Codex |
| --- | --- | --- |
| Tasks and behavior evals | Yes | Yes |
| Trigger evals | Yes | No. Its documented output doesn't say which skill it picks |
| Reports the skills it loads | Yes | No, so it stays unknown |
| Spending limit | `--max-usd` | No |
| Helpers it starts | Reported with identity, end and actions | Named, without what each did, so criteria about them are `unverified` |
| Its own tool sandbox | Unverified until a smoke check | Tried offline before each run |
| Continuing a session, for `handoff:` conditions | Unverified until a smoke check | Unverified until a smoke check |

`CLAUDE_BIN` and `CODEX_BIN` name another executable. Everything that depends on a client is in [`providers.py`](providers.py). It follows the documented output of Claude Code 2.1.354 and Codex 0.179.0, and its tests use stand-ins. A live smoke check of Claude Code 2.1.354 passed on GitHub's Ubuntu 26.04 runner on 2026-12-23: its tool sandbox, continued sessions and helper reports. No live run has confirmed the Codex adapter yet.
