# Agent instructions

Follow [CONTRIBUTING.md](CONTRIBUTING.md) for setup, checks, commit messages and pull requests. In short:

- Write every commit message and pull request title as a [Conventional Commit](https://www.conventionalcommits.org/en/v1.0.0/), such as `fix(installer): keep existing links`. Check a branch with `python3 scripts/check_commits.py --range origin/main..HEAD` before pushing.
- Merge pull requests with a merge commit, so each commit on the branch lands on `main` as written.
- Run `python3 -m unittest discover -s tests -v`, `uv run ruff check .` and `uv run ruff format --check .` before pushing.

## Use the Codepail skills

This repository is worked on with its own skills. For new work:

- Check the skills first and use the one that matches the task. If they aren't installed in your agent, compare the task with the `description` at the top of each `skills/<name>/SKILL.md`, then read and follow the one that fits.
- If another agent or a skill gave you this task, follow its brief instead of choosing a skill.
- Stay within what you were asked to do. Choosing a skill yourself doesn't authorize it to push, open or merge a pull request, or delete anything.
- When you report the result, say which Codepail skill you used, or in a few words why none fit.
