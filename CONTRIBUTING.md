# Contributing to Codepail

Thanks for helping improve Codepail. This guide covers how to set up the repository, run the checks, and write commits and pull requests. Most changes here are written with a coding agent, so these rules apply to agents as much as to people. [AGENTS.md](AGENTS.md) points agents to this file and to the skills. `CLAUDE.md` only imports it, so edit `AGENTS.md`.

## Report a bug or ask for a change

[Open an issue](https://github.com/jesselpalmer/codepail/issues/new/choose) and pick one of four forms:

- **Something is broken:** the installer, plugin, skill ZIPs, website or docs fail, or a skill errors.
- **A skill misfired:** a skill didn't load, loaded when it shouldn't, or made the wrong call. A confirmed misfire becomes an eval case.
- **Agent compatibility report:** how Codepail ran in one agent and version, whether it worked or not.
- **Request a skill or a change:** a new skill, or a change to a skill, the installer or the docs.

For a bug in a skill, include the prompt, the agent you used, the expected behavior, the observed result, and relevant constraints. Remove credentials and private project details first. Report a security problem privately instead, as [SECURITY.md](SECURITY.md) explains.

## Set up

You need Python 3.9 or later, available as `python3`, and git. [uv](https://docs.astral.sh/uv/) is needed only for linting, formatting and the optional PyYAML test.

```sh
git clone https://github.com/jesselpalmer/codepail.git
cd codepail
git config core.hooksPath .githooks              # check commit messages as you commit
git config blame.ignoreRevsFile .git-blame-ignore-revs   # skip formatting-only commits in blame
```

## Run the checks

Run the tests from the repository root. The installer needs only the standard library, and so do the tests apart from one optional check. That check compares each skill's frontmatter with PyYAML and is skipped when PyYAML is missing.

```sh
python3 -m unittest discover -s tests -v                       # without PyYAML
uv run --group test python -m unittest discover -s tests -v    # with the PyYAML check
```

Lint and format Python files with [Ruff](https://docs.astral.sh/ruff/), managed by uv. `pyproject.toml` pins the Ruff version and holds its settings, and `uv run` installs it into a local `.venv` on first use:

```sh
uv run ruff check --fix .
uv run ruff format .
```

Check the skills against [skill-validator](https://github.com/agent-ecosystem/skill-validator)'s best-practice rules: structure, frontmatter, token budgets, unclosed code fences, descriptions that read as keyword lists, and instructions that mix unrelated languages or tools. It needs [Go](https://go.dev/dl/) 1.21 or later, and CI uses the version pinned in `.github/workflows/ci.yml`:

```sh
go install github.com/agent-ecosystem/skill-validator/cmd/skill-validator@v1.8.0
python3 scripts/run_skill_validator.py --bin "$(go env GOPATH)/bin/skill-validator"
```

The script fails on any warning or a high contamination rating in a skill or its references. It allows each skill's `agents/` folder, which holds Codex's metadata, and links to a sibling skill's `SKILL.md`, which the installer places side by side.

CI runs both Ruff commands in check mode, without fixing anything, and checks that `uv.lock` is current. It also runs the tests, including the PyYAML check, on Linux and macOS with Python 3.9 and 3.15, and runs skill-validator. The commit message check is described under [Commit messages](#commit-messages). Commit `uv.lock` whenever you change `pyproject.toml`.

Some tests of the evals run generated code, which needs [bubblewrap](https://github.com/containers/bubblewrap) on Linux. They are skipped without it, and on macOS. CI sets `REQUIRE_ISOLATION=1` on Linux so they can't be skipped there.

## Decide what belongs in a skill

A skill should say what an agent can't work out for itself, and get out of the way of what it can. Five principles guide changes here:

1. **Specify outcomes.** State what must be true at the end and how anyone can tell.
2. **Delegate judgment.** Leave the route to the agent when several work.
3. **Automate deterministic work.** Put exact, repeatable steps in a tested script instead of asking a model to redo them.
4. **Preserve safeguards.** Keep the rules on permission, privacy, data loss, provenance and independent review, whatever the model.
5. **Earn complexity through evidence.** Add, keep or remove a rule because of results. When there are none yet, say so and keep the default.

They come from our reading of Rich Sutton's [The Bitter Lesson](http://www.incompleteideas.net/IncIdeas/BitterLesson.html) (2019). Looking back over 70 years of AI research, it argues that general methods which use more computation, above all search and learning, ended up ahead of methods built on people's own knowledge of a problem. We take from it that detailed instructions about how to think may age badly as models improve, while clear goals and ways to check them should not. That is our hypothesis about coding agents. Sutton did not study them, or Codepail. The aim is to build for the models of tomorrow while delivering value with the models of today.

To test a change, compare it with what we have. [`evals/`](evals/README.md) explains how, and how to decide whether to keep, modify or retire a rule. Change a default only on repeatable evidence. Until then, ship the idea as a variant that people can select in the evals.

## Commit messages

Commits follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/):

```text
type(scope): description

Optional body explaining why the change was made.

Optional footers, such as BREAKING CHANGE: or Refs: #42
```

- **type** is one of the types in the table below.
- **scope** is optional. Use the skill's folder name (`deliver`, `panel`), or `installer`, `plugin`, `website` (the codepail.dev site), `brand`, `readme`, `evals` or `tests`. Scopes are lowercase letters, digits and hyphens.
- **description** says what the commit does in the imperative mood ("add", not "added" or "adds"). Start it in lowercase unless it begins with a name, and leave off the final period.
- Keep the header line to 72 characters. Leave a blank line before the body.
- Mark a breaking change with `!` before the colon, a `BREAKING CHANGE:` footer, or both. For skills, a change is breaking when it renames or removes a skill, changes how a skill is invoked, or changes the handoff between skills.

| Type | Use it for |
| --- | --- |
| `feat` | A new skill, or new behavior in a skill, the installer or the plugin |
| `fix` | A bug fix, including a skill instruction that led agents to the wrong result |
| `docs` | The README, this guide and other documentation |
| `style` | Formatting only, with no change in behavior |
| `refactor` | Restructuring with no change in behavior |
| `perf` | Faster or cheaper behavior |
| `test` | Tests and test scenarios |
| `build` | `pyproject.toml`, `uv.lock` and packaging |
| `ci` | GitHub Actions workflows |
| `chore` | Maintenance that fits nowhere else |
| `revert` | Reverting an earlier commit. Write `revert: <header of the reverted commit>` and name its hash in the body. `git revert` writes `Revert "..."` by default, which the check rejects, so edit the message |

Examples:

```text
feat(retro): ask which sessions to include
fix(installer): keep existing links when the target matches
docs: explain how to uninstall the plugin
ci: check commit messages on pull requests
feat(deliver)!: rename the ship skill to deliver
```

`scripts/check_commits.py` checks the format: the type, the scope's characters, the header length, the final period and the blank line before the body. The mood, the choice of scope and the footers are up to you and your reviewer.

On every pull request, CI checks each commit on the branch except merge commits, and the pull request title. It runs again when you edit the title. The commit-msg hook in `.githooks/` runs the same check on each commit once you set `core.hooksPath` as shown above. It lets `fixup!`, `squash!` and `amend!` commits, and git's own message while a merge is in progress, through locally, but CI rejects the first three, so squash them with `git rebase --autosquash` before you merge. The hook needs `python3` on your `PATH`, which on Windows means Git Bash with Python installed. To check a branch before pushing:

```sh
python3 scripts/check_commits.py --range origin/main..HEAD
```

On 2026-12-20 the older commits on `main` were reworded to follow the convention, which changed every commit hash. If you have a clone or branch from before then, fetch and rebase onto the new `main` with `git rebase --onto origin/main 9c39b0a`, or clone again.

## Pull requests

- Branch from `main` and keep each pull request to one change.
- Give the pull request a title in the same format as a commit header. CI checks it.
- Merge pull requests with a merge commit, not a squash or rebase, so every commit on the branch lands on `main`. Make each one a clean conventional commit, and keep formatting-only commits separate so they can go in `.git-blame-ignore-revs`. GitHub writes the merge commit's message, and the check skips it.
- Update the README and the tests when behavior changes.
- After changing a skill, recheck its website entry, as [Repository layout](#repository-layout) describes.

## Releases

[CHANGELOG.md](CHANGELOG.md) is the only place release notes are written. It follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/): one section per version, newest first, with entries grouped under Breaking, Added, Changed, Removed and Fixed, and each entry naming its skill in bold, such as `- **triage:** ...`. Leave out changes a user wouldn't notice, and anything scoped to `website`, which deploys from `main` on its own. There is no `[Unreleased]` section, so pull requests don't edit the changelog.

1. In a checkout of `main`, run the `release` skill to propose the version and draft its section from the commits since the last tag.
2. Open a pull request titled `chore: release vX.Y.Z` that adds the section as `## [X.Y.Z] - YYYY-MM-DD`, and adds its link at the foot of the file. Edit the notes there until they read well, then merge it with a merge commit. To rehearse the next step first, run it on the pull request's branch with **dry_run** ticked: it makes the draft release with every ZIP, checks it and deletes it, and publishes nothing.
3. Run the **Publish a release** workflow (`.github/workflows/publish.yml`) on `main` with the version. It checks that the version is the newest section in `CHANGELOG.md`, creates the tag and the GitHub Release with that section as its body and one ZIP per skill, and marks the rolling `skills-latest` release as a pre-release. Never edit a release's notes on GitHub: fix `CHANGELOG.md` instead.
4. Open a pull request titled `chore(website): show release vX.Y.Z` that sets `release` in `website/src/site.ts` to `'vX.Y.Z'`. Until it merges, website builds that can see the new tag stop and ask for it, so the site never names a release before it exists.

## Repository layout

- `skills/` holds one folder per skill, each with a `SKILL.md`. After your last change to any file in a skill's folder, reread its entry in `website/src/data/skills.yaml`, fix what no longer holds, and run `npm run review:skills -- <name>` in `website/` to record that you checked it. That needs Node.js 22.23.4 or later, but no `npm ci`. The site's build, which CI runs on your pull request, fails until the entry is up to date. See [Adding or changing a skill](website/README.md#adding-or-changing-a-skill). Keep the installer's prerequisite map and the relative links in each skill aligned. If the handoff between skills becomes incompatible, update their shared workflow version together.
- `install.py` is the standalone installer. It uses only the standard library.
- `.claude-plugin/` holds the plugin and marketplace manifests that publish every skill as one `codepail` plugin. The plugin is the repository root, so it picks up the `skills` folder as it is. After changing a manifest, run `claude plugin validate .` if you have Claude Code. Its warnings about a missing version are expected: without one, plugin updates follow commits. `.claude-plugin/icon.png` is a copy of `brand/png/codepail-icon-1024.png`, so replace both together.
- `brand/` holds the logo, icons, colors and type. See [brand/README.md](brand/README.md). `brand/tokens.css` and `brand/tokens.json` state the same colors, and `tokens.json` and the tables in the brand README state the same roles and hex values. Nothing in the repository generates one from another, so change them together.
- `scripts/` holds repository tooling: the commit message check, the skill-validator wrapper, the skill ZIP builder, the script that copies skills into another repository, the script that publishes a release, the one that copies a changelog section into it, and the one that updates helper checksums.
- `skills/<name>/scripts/` holds the few helpers a skill runs. They use only the standard library and Python 3.9, start only Git, report facts and grant no permission. List each in `HELPERS` in `install.py`, link it from its `SKILL.md`, and run `python3 scripts/update_checksums.py` after you have reviewed a change to one. The installer refuses a helper that doesn't match.
- `evals/` holds the evals. `tasks/` has one folder per executable case, and `variants/` the changes under test.
- `tests/` holds the unit tests and the agent test cases.
- `.github/ISSUE_TEMPLATE/` holds the issue forms. Their agent lists match the README's compatibility table, so add a new agent in both places. codepail.dev links to the forms by file name, and its build stops if one is missing.

Installer tests use temporary homes. Skill tests check each `SKILL.md` against the Agent Skills specification and Claude's extra rules (no `anthropic` or `claude` in names, no angle brackets in names or descriptions), require `license: MIT` in the frontmatter so that a skill copied on its own still names its license, reject Codex's `$name` prefix and Claude Code's `` !`command` `` syntax in instructions, allow the name Codex only beside `fork_turns`, and check that relative links in the README, this guide, `AGENTS.md`, `brand/README.md`, the skills and the test cases resolve. `tests/test_plugin.py` checks the plugin and marketplace names, the repository URL, the `./` source, that neither manifest sets a version and `plugin.json` adds no skills folder, that the icon is a 1024 px PNG matching the brand icon, the README's clone URL, and that the old repository name appears only in the rename note. `tests/test_brand.py` checks that `brand/tokens.css` and `brand/tokens.json` state the same colors, that every color role names a defined color for light and for dark, that the brand README's role table and the hex values in its color table match `tokens.json`, that the README shows no hex value `tokens.json` lacks, and that text keeps the 4.5:1 contrast the brand README requires. It does not read the uses, the comments or the contrast figures stated in prose. The [workflow scenarios](tests/workflows.md) and the individual skill cases linked there describe the decisions each skill should lead to. [`evals/`](evals/README.md) runs those cases against Claude Code or Codex and grades the responses, and runs trigger queries that check each description picks the right skill, following Anthropic's skill-creator method. It also gives agents small real tasks and checks the work they leave. `tests/test_evals.py` checks that every skill has enough cases and queries.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
