# Agent instructions

Follow [CONTRIBUTING.md](CONTRIBUTING.md) for setup, checks, commit messages and pull requests. In short:

- Write every commit message and pull request title as a [Conventional Commit](https://www.conventionalcommits.org/en/v1.0.0/), such as `fix(installer): keep existing links`. Check a branch with `python3 scripts/check_commits.py --range origin/main..HEAD` before pushing.
- Merge pull requests with a merge commit, so each commit on the branch lands on `main` as written.
- Run `python3 -m unittest discover -s tests -v`, `uv run ruff check .` and `uv run ruff format --check .` before pushing.
