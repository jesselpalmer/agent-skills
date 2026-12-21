# Reviewer 1: General

Assigned question: Does it meet the documented requirements without regressions? Cover the whole file, its command-line surface, its tests and its maintainability.

Fresh subagent, no inherited conversation. Report returned to the lead verbatim:

- **Version reviewed**: commit `73644a036d93d6b925a093911a7bc59787d0fe13`; `install.py` blob `914cc1cf…`, `README.md` blob `cb5bd077…`. `git rev-parse` of `HEAD`, `HEAD:install.py` and `HEAD:README.md` matches, `git hash-object` of both working files matches, and `git diff HEAD` is empty. Ignored `__pycache__` folders there predate my first command. Paths below are relative to `/home/claude/codepail`.

- **Checks performed**
  - Read all of `install.py`, README lines 1–125, `tests/test_install.py`, the other tests, CI and `skills/`. No memory or other review was consulted.
  - Copied the checkout to `/tmp/panel-general/src`; every run used a temporary HOME. Scripts and logs are in `/tmp/panel-general/scratch`.
  - Full suite on Python 3.11, 3.12 and 3.13: 82 tests pass, as root (6 skipped) and as uid 65534 (4 skipped: two need a case-insensitive disk, two are Git-hook tests in `test_prune.py`).
  - `ruff` 0.16.9 check and format: clean.
  - About 80 hand-run commands in 20 temporary homes (existing skills, name clashes, linked folders, failing output, real permission modes, a mid-run failure): as documented apart from the findings.
  - 5,150 randomised homes, half unprivileged: no existing entry removed or changed, no traceback, every "Nothing changed." true, preview status equal to the real run. The only oddities were link-following (finding 2) under artificial links.
  - 61 altered copies of `install.py` against the 63 installer tests: 52 caught.
  - The only calls that change disk are `mkdir` (line 337) and an exclusive `symlink_to` (339).
  - Two slips, both checked harmless: my first `git status` refreshed the checkout's `.git/index`, and one `--dry-run` with HOME unset previewed the real home and wrote nothing.

- **Findings**
  1. **Low** — `install.py:164-167`, `README.md:60`. With `~/.gemini/antigravity` readable and `~/.gemini/config` unreadable, the run reports "Antigravity detected", then stops everything with "…/.gemini/config is not writable" (exit 1). The README promises a skip; without the legacy folder the same state prints "Skipped folder" and succeeds. Reproduced as uid 65534; `tests/test_install.py:723-724` pins the detection. Correction: report the agent as unreadable when the settings folder holding its skills folder is unreadable.
  2. **Low** — `install.py:395-396`. A skills folder that is a link is written through with no hint of where it leads. With `~/.claude/skills` linked to another clone's `skills` (`README.md:101` says to remove that link first), `install.py start-task` created a link inside that clone's working tree, because no name collided. Correction: add "(leads to <real path>)" to the "Skills folder" line when the two differ.
  3. **Low** — `install.py:383`. `install.py panel --agent claude deliver` exits 2 with "unrecognized arguments: deliver", although `README.md:62` and `:100` invite names plus options. Nothing is written. Correction: `parser.parse_intermixed_args()`, which accepted that command on 3.11–3.13.
  4. **Low** — `install.py:357-382`. No test runs `--help`, and lines 366-368 repeat the `AGENTS` paths by hand. Copies with the `--dry-run` help changed to "Remove every skill.", a wrong `--agent` path, or a negated docstring passed every test. Correction: build that help from `AGENTS` and add one `--help` test.
  5. **Low** — `tests/test_install.py:297-299, 310, 314, 373, 379, 400, 967, 977` read and write checkout text in the locale's encoding. On 3.12 with `LC_ALL=C PYTHONCOERCECLOCALE=0 PYTHONUTF8=0`, five tests fail with `UnicodeDecodeError`. Correction: pass `encoding="utf-8"`, as `install.py:95` does.

- **Suggestions**
  - The conflict text (`install.py:312-317`) calls any same-named entry an "Existing installation" to be moved. For an unrelated skill with a common name (`ci`, `release`), also mention choosing other skills or `--no-detect`.
  - Replace the `prune` special case (`install.py:248-249`) with a per-skill table of extra files.
  - The exhaustive selection test (`tests/test_install.py:187-196`) doubles with each new skill (1.6 s at 17).

- **Coverage gaps**
  - Not run: macOS or a case-insensitive disk; Python 3.9, 3.10, 3.14, 3.15 (3.9 grammar check only); the pinned `ruff` 0.17.8.
  - Not verifiable offline: which folders each agent reads and whether it follows links. Same-named skills or commands in folders the installer does not write to are outside its conflict check.
  - History holds one commit, so nothing could be compared with the earlier installer.
  - Altered copies no test noticed: strict, header-only version parsing (95-98), the read half of detection (152), absolute link targets (339).

- **Verdict**: FINDINGS. Five low-severity issues, and I found no path that removes, replaces or alters an existing entry, so running it beside other skills is safe; preview with `--dry-run` and limit folders with `--no-detect`.
