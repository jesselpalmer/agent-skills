# Skill evals

These evals check what the unit tests cannot: whether an agent picks the right skill for a request, and whether it makes the right decisions once it has. They follow the method in Anthropic's [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator) and the Agent Skills guides on [evaluating skills](https://agentskills.io/skill-creation/evaluating-skills) and [optimizing descriptions](https://agentskills.io/skill-creation/optimizing-descriptions).

Both runners drive Claude Code (`claude -p`) in a temporary project that holds a copy of every skill, so they need Claude Code and either a signed-in account or `ANTHROPIC_API_KEY`. The agent under test may read files but not run commands, edit files or use the web, so it simulates its decisions. The runners load only that project's settings, so your own skills, plugins and MCP servers don't take part. They use only the standard library.

## Trigger evals

[`triggers.json`](triggers.json) holds realistic requests that don't name a skill. Each names the skill an agent should load first, or `null` when no skill fits. Because every skill is installed, each query that expects another skill, or none, is a near miss for the rest.

```sh
python3 evals/run_triggers.py                       # every query, 3 runs each
python3 evals/run_triggers.py --skill triage --runs 5
python3 evals/run_triggers.py --model claude-haiku-5-5
```

A query passes when the expected skill is the first one loaded in at least half its runs. Run the trigger evals after changing a description. `--export DIR` writes skill-creator's per-skill `{query, should_trigger}` sets, which its `run_loop.py` can use to tune one description.

## Behavior evals

The scenario tables in [`tests/`](../tests/workflows.md) are the behavior evals. Each row is a prompt with its facts and the expected behavior.

```sh
python3 evals/run_scenarios.py --list --skill prune
python3 evals/run_scenarios.py --skill prune --out evals-out
python3 evals/run_scenarios.py --case triage-3 --no-baseline
```

Each case runs with the skills installed and again without them, as a baseline. A separate grader session checks each sentence of the expected behavior against the response and must quote evidence for a pass. Results use skill-creator's layout (`eval_metadata.json`, and `grading.json` with `text`, `passed` and `evidence`), so its viewer and analysis prompts can read them. `--export DIR` writes an `evals.json` per skill in skill-creator's format.

Read the results the way skill-creator suggests: an expectation that passes without the skill too adds nothing, one that fails in both is probably a bad case, and one that passes only with the skill shows what the skill adds.

## Keeping evals in shape

`tests/test_evals.py` runs with the unit tests. It checks that every skill has at least three scenario cases and three trigger queries, as Anthropic's best-practices checklist asks, that there are near-miss queries with no matching skill, that trigger queries don't invoke their skill by name, and that both runners work against a stand-in for Claude Code.

When you add a skill, add a scenario file in `tests/` named after it and trigger queries for it. When you change a skill's behavior, add or update its scenarios.

## In CI

The [Skill evals](../.github/workflows/evals.yml) workflow runs either suite by hand from the Actions tab, optionally for one skill or model, and uploads the results. It needs an `ANTHROPIC_API_KEY` repository secret. Anthropic suggests testing with every model you plan to use, so run it once per model when a skill changes substantially.

The runners only support Claude Code today. Other agents read the same skills, but each prints its runs in its own format.
