# Recorded skill runs for the website demos

Recorded by the website design thread on 2026-12-20. Every run is real: a fresh agent was given only the skill file and the prompt, against `jesselpalmer/codepail` at commit `73644a036d93d6b925a093911a7bc59787d0fe13`. Nothing here was written by hand to look like output. All agents were Claude Fable 5.2 in a cloud session.

All three runs are about the installer, so the site can tell one story: CI failed on the installer's tests, `coverage` audited what those tests would miss, and `panel` reviewed whether the installer can damage an existing setup.

| Folder | Prompt | Result |
| --- | --- | --- |
| `ci/` | `/ci Diagnose the failures on PR #21.` | Nothing failing now. One historical failure (run 50597996231, `test (macos-latest, 3.9)`), cause: a test assumption that breaks on Xcode's Python 3.9.6. Confidence high. Three items listed as not verified. |
| `panel/` | `/panel Review install.py. Can it replace or remove anything it didn't create?` | FINDINGS. No way found to replace or remove anything. Six low-severity findings. Three fresh reviewers. |
| `coverage-installer/` | `/coverage Audit only. What could break in install.py without failing a test?` | 100% line and branch coverage, yet 69 of 646 one-line variants pass the whole suite. Nine ranked gaps, each confirmed three ways. |

## Files

- `report.md`: exactly what the agent showed the user.
- `steps.json`: an array of `{n, summary, command?, excerpt?}` in the order things ran. `command` is verbatim. A step without `command` used a file tool or, in `panel/`, was a subagent.
- `actions.md` (ci, coverage-installer): the agent's own complete log, the source for `steps.json`.
- `panel/lead-notes.md`, `panel/reviewer-*.md`: the scope recorded before dispatch, and each reviewer's report verbatim.

## Caveats to keep visible on the site

- **ci excerpts.** The agent logged each command and what it established, not raw output. The 12 excerpts in `ci/steps.json` were produced afterwards by replaying the same commands over the API responses and logs the run saved in `/tmp/ci-demo`. Each carries `excerpt_source` saying so. Steps that called the GitHub API have no excerpt.
- **panel.** The lead was the design thread's own session, following `skills/panel/SKILL.md`. Reviewer steps have no `command`: the reviewers returned reports, not command logs. Excerpts are quoted from those reports.
- **coverage-installer.** The agent says entries 1 to 66 of its log were written from its session record after they ran, and could not be compared with a recording afterwards. Entries 70 to 96 re-check the numbers against saved files. No excerpts.
- **Linux only.** Nothing here ran on macOS. The reports say so.
- **Links.** Reports link to `github.com/jesselpalmer/codepail`. Log paths say `agent-skills` where they predate the rename.
- Actions logs expire on GitHub (90 days by default), so the run links in `ci/report.md` will outlive their logs. `ci/actions.md` is the durable record.

## Worth the maintainer's attention before launch

The panel and the coverage audit found real, small issues in `install.py` and its tests. See `panel/report.md` (six findings) and `coverage-installer/report.md` (nine gaps). The site can show these honestly, ideally next to the commits that fix them.
