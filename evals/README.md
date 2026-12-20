# Skill evals

These evals check what the unit tests cannot: whether an agent picks the right skill for a request, and whether it makes the right decisions once it has. They follow the method in Anthropic's [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator) and the Agent Skills guides on [evaluating skills](https://agentskills.io/skill-creation/evaluating-skills) and [optimizing descriptions](https://agentskills.io/skill-creation/optimizing-descriptions).

Both runners drive Claude Code (`claude -p`) in a temporary project that holds a copy of every skill, so they need Claude Code and either a signed-in account or `ANTHROPIC_API_KEY`. They run on macOS and Linux. The agent under test may read files but not run commands, edit files or use the web, so it simulates its decisions. The runners load only that project's settings, so your own skills, plugins and MCP servers don't take part. They use only the standard library.

Each runner first checks that Claude Code can reach the model. A run that can't finish, because of a bad key or model name, a rate limit or a timeout, is reported as an error, never as a result. The runners exit with 3 when any run could not finish, 1 when an eval failed, and 2 for bad arguments.

## Trigger evals

[`triggers.json`](triggers.json) holds realistic requests that don't invoke a skill by name. Each names the skill an agent should load first, or `null` when no skill fits. `also` lists other skills that are a fair first pick. Because every skill is installed, a query that expects another skill, or none, is a negative case for the rest, and the closest ones are near misses.

```sh
python3 evals/run_triggers.py                       # every query, 3 runs each
python3 evals/run_triggers.py --skill triage --runs 5
python3 evals/run_triggers.py --model claude-haiku-5-5
```

Write queries with enough substance and context that an agent would want a skill. As skill-creator notes, agents answer simple, one-step requests directly, whatever the descriptions say, so those queries test nothing. In the first Skill evals run, "Is this a minor or a major bump?" picked no skill in any of its three runs.

A query passes when the expected skill, or one listed in `also`, is the first one loaded in at least half its runs. A query with any run that could not finish is reported as an error, not scored. Run the trigger evals after changing a description. `--export DIR` writes skill-creator's per-skill `{query, should_trigger}` sets, which its `run_loop.py` can use to tune one description.

## Behavior evals

The scenario tables in [`tests/`](../tests/workflows.md) are the behavior evals. Each row is a prompt with its facts and the expected behavior.

```sh
python3 evals/run_scenarios.py --list --skill prune
python3 evals/run_scenarios.py --skill prune --out evals-out
python3 evals/run_scenarios.py --case triage-3 --no-baseline
```

Each case runs with the skills installed and again without them, as a baseline. The agent sees only the prompt and facts, framed as a simulation. A prompt that starts with a skill call, such as `` `prune all` `` or ``Bare `triage` ``, tells the agent that the user invoked that skill directly. A paragraph of a file's introduction that starts with "Unless a case says otherwise" sets defaults for its cases and is given to the agent too. The rest of an introduction is for whoever runs the checks.

A separate grader session checks each sentence of the expected behavior against the response, so write one claim per sentence. The grader is asked to quote evidence for each pass. Case ids number the rows of a file in order, so adding a row renumbers the ones after it.

Each run's files use the layout and field names of skill-creator's eval viewer (`eval_metadata.json`, `outputs/`, and `grading.json` with `text`, `passed` and `evidence`), so the viewer can show them. `benchmark.json` holds this runner's own totals. `--export DIR` writes an `evals.json` per skill in skill-creator's format.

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

The [Skill evals](../.github/workflows/evals.yml) workflow runs the trigger or scenario suite, or both, by hand from the Actions tab, optionally for one skill or model, and uploads the results. It needs an `ANTHROPIC_API_KEY` repository secret. The scenario suite needs a skill, because all of them with baselines and grading would take longer than a job may run. Anthropic suggests testing with every model you plan to use, so run it once per model when a skill changes substantially.

## Quality scores

The workflow's `quality` suite runs [skill-validator](https://github.com/agent-ecosystem/skill-validator)'s LLM judge instead of the evals, for one skill or all of them. It rates each `SKILL.md` from 1 to 5 on clarity, actionability, token efficiency, scope discipline, directive precision and novelty, writes the tables to the run's summary, and uploads the scores. Low scores point at what to edit; they don't fail the run, but a skill that can't be scored does. The judge defaults to `claude-sonnet-5-5`, and the model input picks another. To score one skill locally with the same judge, install skill-validator as [CONTRIBUTING.md](../CONTRIBUTING.md#run-the-checks) shows, set `ANTHROPIC_API_KEY`, and run:

```sh
"$(go env GOPATH)/bin/skill-validator" score evaluate --model claude-sonnet-5-5 --skill-only --rescore skills/<name>
```

Scores are cached in each skill's `.score_cache/`, which git ignores. The cache doesn't notice edits, so pass `--rescore` after changing a skill.

The runners only support Claude Code today. Other agents read the same skills, but each prints its runs in its own format.
