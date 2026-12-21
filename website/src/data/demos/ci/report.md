# CI diagnosis: PR #21

**Nothing is failing on [PR #21](https://github.com/jesselpalmer/codepail/pull/21) now.** It merged today at 08:17:35 UTC. All five checks passed on its final head (`bd6a585`), and all seven passed on the merge commit on `main` (`73644a0`).

The only failure in the PR's history is the `test (macos-latest, 3.9)` job in the first CI run, on an earlier commit. The next commit fixed it. I refreshed every status below at 08:41 UTC on 2026-12-20.

## The failure

| | |
| --- | --- |
| Workflow | `CI` (`.github/workflows/ci.yml`). This PR added it, and this was its first run. |
| Run | [CI #1](https://github.com/jesselpalmer/codepail/actions/runs/50597996231), ID 50597996231, attempt 1, `pull_request` event |
| Job | [`test (macos-latest, 3.9)`](https://github.com/jesselpalmer/codepail/actions/runs/50597996231/job/156126324793), ID 156126324793 |
| Commit checked out | `3d99613`, GitHub's merge of the PR head at that time (`63639a9`) into `main` at `a28549f` |
| First failing step | Step 4, `uv run --no-dev python -m unittest discover -s tests -v`, exit code 1 |
| Test result | 82 ran, 8 failures, 1 skipped |

The 8 failures come from two tests in `tests/test_install.py`:

- `test_invalid_extra_folders_write_nothing`, line 532, in all 7 of its sub-cases
- `test_unknown_agent_writes_nothing`, line 885

Each test runs the installer with `HOME` set to a new temporary folder, then asserts that nothing new appeared in it. Both found a `Library` folder. From the job log, with timestamps removed:

```
FAIL: test_unknown_agent_writes_nothing (test_install.InstallerTests)
...
    self.assertEqual({p.name for p in self.home.iterdir()}, {self.repo.name})
AssertionError: Items in the first set but not the second:
'Library'
```

The first test reports the same folder and `First list contains 74 additional elements.`

The run's other four jobs passed (`lint` and three `test` jobs). The matrix sets `fail-fast: false`, so none was cancelled. The failing job's only other non-success step is the `setup-uv` post step, which was skipped after the failure.

## Cause

**A test assumption that does not hold on Apple's Python. Confidence: high.**

uv ran the macOS 3.9 job with the Python that ships with Xcode. Running the installer under that interpreter left a `Library` folder in the test's temporary home. The two tests count anything new in that folder as a write by the installer, so they failed. Nothing points at the installer itself.

Cause type: product, in the tests. It is not a workflow, flake, infrastructure or cost failure.

Evidence:

- **The interpreter.** The failing job's log says `Using CPython 3.9.6 interpreter at: /Applications/Xcode_26.6.app/Contents/Developer/usr/bin/python3`.
- **Other interpreters passed on the same commit.** In the same run, macOS with Homebrew's Python 3.15.3 passed. So did Ubuntu with Python 3.9.25 and 3.15.3, both downloaded by uv. The trigger is not macOS or Python 3.9 in general.
- **The fix is one file.** The next commit, [`16f37ab`](https://github.com/jesselpalmer/codepail/commit/16f37ab665a0d8401b011448803319a6cb742d9b), changes only `tests/test_install.py` (10 lines added, 3 removed). It sets `PYTHONDONTWRITEBYTECODE=1` when the tests run the installer. Its message says Apple's build caches bytecode under `~/Library/Caches`.
- **The same job passes with that change and nothing else.** [CI #2](https://github.com/jesselpalmer/codepail/actions/runs/50598144747) tested `16f37ab` merged into the same base. Its [macOS 3.9 job](https://github.com/jesselpalmer/codepail/actions/runs/50598144747/job/156126779191) used the same workflow file, runner image (`macos-26-arm64` 20261215.0569.1), uv (0.14.0) and interpreter, and both tests passed. They also passed in the same job in the four runs after that, including the [PR head](https://github.com/jesselpalmer/codepail/actions/runs/50600821102/job/156135103030) and [`main`](https://github.com/jesselpalmer/codepail/actions/runs/50600946970/job/156135501207).
- **The tests are older than the PR.** Both assertions, and the way the tests start the installer, were already on `main` at `a28549f`. The PR added the CI workflow, so this run was the first time CI ran them.

Ruled out:

- **Flake.** The same extra folder turned up in both tests, each with its own temporary home, and never again once bytecode writing was off. Only one attempt exists on the failing commit, though, so I can't show that the failure repeats.
- **Infrastructure.** The runner completed the job normally. The job carries a notice about macOS arm64 queue times, but it started 3 seconds after the run was created.
- **Cost.** Neither the annotations nor the log mention billing or a spending limit.

## All checks on the PR

| Commit | Run | Result |
| --- | --- | --- |
| `71c2c19`, `71f125a` | none | No checks. `63639a9` is the commit that adds `ci.yml`, and CI #1 on that commit is the workflow's first run. |
| `63639a9` | [CI #1](https://github.com/jesselpalmer/codepail/actions/runs/50597996231) | 4 passed, 1 failed (above) |
| `16f37ab` | [CI #2](https://github.com/jesselpalmer/codepail/actions/runs/50598144747) | 5 of 5 passed |
| `d0fbf72` | [CI #3](https://github.com/jesselpalmer/codepail/actions/runs/50600369963) | 5 of 5 passed |
| `48259b1` | [CI #4](https://github.com/jesselpalmer/codepail/actions/runs/50600607410) | 5 of 5 passed |
| `bd6a585`, the final PR head | [CI #5](https://github.com/jesselpalmer/codepail/actions/runs/50600821102) | 5 of 5 passed. Its macOS 3.9 job checked out `f9848a2`, GitHub's merge of this head into `main` at `a1d7fb3`. |
| `73644a0`, the merge commit on `main` | [CI #6](https://github.com/jesselpalmer/codepail/actions/runs/50600946970), plus the release and dependency graph workflows | 7 of 7 passed |

Every run has one attempt, and none is a merge-queue run.

- **Required checks:** none. `main` has no branch protection and no rulesets as of this report, so every check here is optional.
- **Other providers:** only GitHub Actions posted check runs on these commits. On the two commits where I also checked suites and statuses (`63639a9` and `bd6a585`), seven other apps (`travis-ci`, `claude`, `vercel`, `cursor`, `graphite-app`, `greptile-apps`, `cloudflare-workers-and-pages`) each have a check suite that is still queued with no check runs, and there are no commit statuses. That is no result. It is not a pass.
- **Skipped tests:** the failing job skipped `test_frontmatter_matches_a_yaml_parser` ("PyYAML is not installed"), as the three passing test jobs in that run did. On the PR head, the same job runs that test and it passes.

## Next action

None. The fix is in the PR head and on `main`, and both are green. Rerunning CI #1 would only test the old commit again.

## What I did, and what I could not verify

Everything was read-only: GitHub API reads and reads of the local checkout. I reran nothing, edited nothing, wrote nothing to GitHub, and ran no project code. Paths in the logs say `agent-skills` because the runs predate today's rename.

Not verified:

1. **What was in `Library`.** unittest cut the diff short, so the log never lists the 74 entries, and the run has no artifacts. That they were bytecode caches rests on the fix commit's message and on the fix working. The smallest check: on a macOS runner with Xcode's Python 3.9.6, run the installer with `HOME` set to an empty temporary folder, then list `$HOME/Library`.
2. **Whether `main` at `a28549f` fails the same way.** No CI ran on it. I could not reproduce the failure either: it needs macOS with Xcode's Python, and this machine runs Linux.
3. **The other seven apps' settings.** I can't see whether they are set up to report on this repository.
