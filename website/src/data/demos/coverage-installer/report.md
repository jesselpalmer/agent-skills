# Coverage audit: `install.py`

Audit only. Nothing in the checkout was edited and no tests were added to it.

## Answer

The tests run every line and branch of `install.py`, and they catch most small regressions. Nine regressions still pass all 82 tests, and three more kinds of change pass where I found no stated requirement. The three that matter most:

1. **The installer stops working when it is run through a symlinked path.**
2. **`--agent all` skips Claude Code and still reports success.**
3. **An existing read-only skills folder is no longer refused before links are made.**

Each of the nine was confirmed three ways. I made the change in a copy of the checkout and the whole suite still passed, both as an unprivileged user and as root. I ran the changed installer in a temporary home and saw the wrong behaviour. Then I ran the assertion named for it as a throwaway test outside the checkout: it passes with the unchanged installer and fails with the change.

## Baseline

- **Revision:** `73644a0` on `main`, same as `origin/main`, no local changes.
- **Where I looked:** `install.py`, the README's Install and Development sections, `pyproject.toml`, `.github/workflows/ci.yml`, and `tests/test_install.py`, the only test file that imports or runs the installer.
- **Suite:** `python3 -m unittest discover -s tests -v` (`README.md:223`, and `ci.yml:36` with PyYAML required). 82 tests, no failures, on Linux with Python 3.13.18. As an unprivileged user 4 are skipped, as root 6:
  - 2 need a case-insensitive disk: `test_equivalent_spelling_on_case_insensitive_filesystem` and `test_letter_case_cannot_reach_inside_the_skills_folder`.
  - 2 in `test_prune.py` skip with `Git lacks configured hooks` (Git 2.43.0 here). They do not touch the installer.
  - 2 permission tests skip only for root: `test_unreadable_settings_folder_is_skipped_with_a_note` and `test_unwritable_agent_folder_writes_nothing`.
- **Coverage:** the project has no coverage tooling or settings, so I measured with coverage.py 7.18.0 from a throwaway environment. `install.py`: 229 of 229 statements and 100 of 100 branches. That counts the test process and 156 installer subprocesses. Measured as root.
- **Beyond line coverage:** since every line already runs, I looked for regressions the assertions miss. I made 646 single changes to `install.py` (637 generated, 9 hand-written) and ran `tests/test_install.py` against each. 577 failed a test, with the same result on a second run. 69 passed, and all 69 also passed the whole suite as user and as root.

## Confirmed gaps, ranked

Test line numbers are in `tests/test_install.py`.

### 1. Running the installer through a symlinked path

- **Code:** `install.py:21` resolves the checkout's real location with `Path(__file__).resolve()`. `install.py:264` then rejects any skill file whose real path differs from its path under that folder.
- **What slips through:** with `.resolve()` dropped from line 21, all 82 tests pass. `python3 ~/checkout-link/install.py panel`, where `checkout-link` is a symlink to the checkout, then ends with `Installation stopped. Expected a regular file in this checkout at ~/checkout-link/skills/panel/SKILL.md` and exit status 1. The unchanged installer links `panel`. `cd ~/checkout-link && python3 install.py --dry-run triage` works either way, so a check from inside the folder would not show it.
- **Why it ranks first:** `README.md:62` promises that the installer works from any directory when invoked by path. Anyone who runs it by a path that crosses a symlink gets no install at all, and no test runs the installer that way.
- **Nearest test:** the tests start the installer at `:77`, `:140` and `:876`, always by a path under `self.home = Path(temp.name).resolve()` (`:58`). A symlink to the checkout appears only as a destination folder (`:526`, `:596`), never as the script's path.
- **Assertion that would catch it:** with `alias = self.home / "checkout link"` a symlink to `self.repo`, as at `:526`, `self.cli("panel", repo=alias)` succeeds and `self.assertLinked(self.dest, ["panel"])` holds.

### 2. `--agent all`

- **Code:** `install.py:387` expands `all` to every agent in `AGENTS`.
- **What slips through:** with `all` expanding to every agent except `claude`, all 82 tests pass. On a fresh home, `python3 install.py --agent all panel` then exits 0 with links in `~/.agents/skills` and `~/.gemini/config/skills` and nothing under `~/.claude`.
- **Why it ranks second:** `README.md:60` says `--agent all` links into the Claude Code and Antigravity IDE folders. The run reports success, so a missing folder is easy to overlook.
- **Nearest test:** `test_undetected_agents_are_skipped_unless_requested` (`:492-502`) runs `--agent all` only after `--agent claude` has already linked `~/.claude/skills` (`:498-499`), and then checks only the Antigravity folder (`:501-502`). Leaving out `antigravity` instead does fail this test.
- **Assertion that would catch it:** on a fresh home, `self.cli("--agent", "all", "panel")`, then `assertLinked` for both `self.claude_dest` and `self.antigravity_dest`.

### 3. An existing skills folder that is read-only

- **Code:** `install.py:318-321` finds the nearest existing folder for each folder that needs links, starting with the folder itself, and refuses the run when that one is not writable.
- **What slips through:** with the search starting at the parent (`folder` dropped from the tuple on line 319), all 82 tests pass. With `~/.claude/skills` present and read-only, and the installer run as an unprivileged user, the unchanged installer stops with `Cannot create links in ~/.claude/skills because ~/.claude/skills is not writable. Nothing changed.` The changed one links `~/.agents/skills/panel` first, then stops with `[Errno 13] Permission denied` and `Links made before this remain: 1 in ~/.agents/skills.`
- **Why it ranks third:** `README.md:64` says folders the installer cannot write to are found before any link is added. The failure is loud, but it leaves a partial install where the unchanged installer leaves nothing.
- **Nearest tests:** `test_unwritable_agent_folder_writes_nothing` (`:729-737`) makes `~/.claude` read-only, and `test_permission_checks_do_not_depend_on_the_user` (`:685-717`) denies access to `~/.claude` through a patched `os.access`. In both, `~/.claude/skills` does not exist, so the folder that gets checked is always a parent.
- **Assertion that would catch it:** create `self.claude_dest` and make it read-only. Then `self.refused("panel", message=f"because {self.claude_dest} is not writable")` and `self.assertFalse(self.dest.exists())`. That form has to skip for root. Denying `self.claude_dest` through a patched `os.access` and expecting the same `ValueError` from `self.run_install(["panel"], [self.dest, self.claude_dest])` also fails with the change when run as root.

### 4 to 9. Smaller gaps

| # | What could break | Code | Why no test fails | Assertion that would catch it |
| --- | --- | --- | --- | --- |
| 4 | A skill is installed although its `SKILL.md` is a symlink to a file outside the checkout. A missing `SKILL.md` is reported as `[Errno 2] No such file or directory` instead of `Expected a regular file in this checkout at …`. | `install.py:247`, `:264` | Redirected files are tested only for prune's helper (`:318-349`). Tests of a missing `SKILL.md` look only for the path in the output (`:226`, `:288`, `:312`), which the later read at `install.py:266` also prints. | Replace `skills/panel/SKILL.md` with a symlink, then `self.refused("panel", message=f"Expected a regular file in this checkout at {file}")`. Assert the same message for a missing file. |
| 5 | `--help` exits 1 with a traceback. | `install.py:357-382` | No test runs `--help`. A `%` added to the `--into` help text makes `--help` fail with `ValueError: unsupported format character` while installs still work. 17 generated changes to help text, metavars, the description and the formatter also pass. | `self.assertIn("usage:", self.cli("--help"))`. It catches the traceback. It does not catch the 17 wording changes, which would need assertions on the help text itself. |
| 6 | `--into` a folder inside another skills folder is accepted when the outer folder is a symlink. With `~/.claude/skills` a symlink to `~/shared`, `--into ~/shared/sub` links into both. `--into ~/shared/panel/extra` stops midway with two links made. The later check at `install.py:329-335` still keeps it out of the checkout. | `install.py:235` | Nesting is tested only with plain paths (`:534`, `:542`). | With `self.claude_dest` a symlink to another folder, `--into <that folder>/sub` is refused with `is inside {self.claude_dest}` and nothing is written. |
| 7 | `--into ~/x/../other/skills`, where `~/x` is a symlink, follows the link. The links land in `~/elsewhere/other/skills` instead of `~/other/skills`. | `install.py:187`, reason in the comment at `:185-186` | In `test_dot_dot_in_an_extra_folder_is_resolved_by_name` (`:550-556`) the link before the `..` does not exist yet when the path is read, so both readings give the same folder. | The same check with a symlink that already exists before the `..`, as the home-folder test has (`:754-762`): `--into ~/x/../other/skills` links into `~/other/skills`. |
| 8 | A `workflow-version` line outside the header is accepted, so a skill with no version in its header passes the version check. With a second change, so does a header whose version line is commented out with `#`. | `install.py:95`, `:98`, convention in the comment at `:91-92` | The only test of a missing line removes it from the whole file (`:234-235`). | Header without the line, body with it, then `self.refused("panel", message=f"Missing workflow version in {file}")`. The same with the header line commented out. |
| 9 | An agent's settings folder that can be searched but not read (mode 300) is treated as detected, and the preview lists links for it, instead of `Skipped folder`. | `install.py:152`, contract at `README.md:60` | The real-permission test removes all access (`:670`). The patched one denies only search (`:713`). | Deny only `os.R_OK` on `~/.claude` and expect `install.detect_agents(self.home)` to report it as unreadable. |

## Unclear requirements

These changes also pass every test. I found nothing that says what the behaviour should be, so they are not ranked.

- **Progress lines.** `Would link` and `Linked` can name the wrong source (`install.py:325`, `:353`). I ran both. A change that prints only the first `(same as …)` note (`install.py:397`) also passes. I read that one but did not run it by hand. `assertLine` checks only the start of a line (`:176-178`). Five changes to these lines pass.
- **Locale.** Reading `SKILL.md` with the locale's encoding instead of UTF-8 (`install.py:95`) passes. Under `PYTHONUTF8=0 PYTHONCOERCECLOCALE=0 LC_ALL=POSIX`, the changed installer refuses `--dry-run coverage` with `Cannot read …/triage/SKILL.md as UTF-8: ordinal not in range(128)`. The unchanged one works. No test runs under a non-UTF-8 locale.
- **Message wording.** Ten pieces of message text can change unnoticed. I did not run these by hand. Examples are `Use one complete release.` (`install.py:268`), `Rerun after fixing this.` (`install.py:351`), and `Nothing changed.` in two messages (`install.py:189`, `:236`).

## Not verified

- **macOS and case-insensitive disks.** The two letter-case tests were skipped in every run. I could not mount a case-insensitive filesystem here: a casefold tmpfs mount failed, and the kernel is built without `CONFIG_UNICODE`. From reading them, neither exercises the scenarios in findings 1 to 9, but I did not run them.
- **Python 3.9 and 3.15.** CI uses these versions. I ran only 3.13.18, so the `--help` failure in finding 5 was seen on 3.13 only.
- **Running the suite as root.** Four of the 577 caught changes are caught only by the two tests that skip for root, so they pass when the suite runs as root. I checked those four and did not rerun all 577 as root. They are at `install.py:318` (the first folder's write check), `:320` (the write bit) and `:399` (the second `Skipped folder` note).
- **Changes with no visible effect.** I judged 22 of the 69 passing changes to alter nothing a user of the command could see on Linux or macOS. One example is the `"absent"` label at `install.py:149`, which nothing compares against. I judged these by reading each one and did not run them by hand. One more only changes the error text when a broken link appears mid-run (`install.py:345`), also judged by reading.
- **Sampling.** The 646 changes are one edit each. A regression that spans several lines could behave differently.

## Evidence

Everything ran in a disposable copy under `/tmp/coverage-demo`, with a throwaway `HOME` and the real home folder hidden from the test processes. `git status` in the checkout is clean at `73644a0`, and its files are identical to the copy. One thing I cannot account for: Git's index file there was rewritten at 08:36 during the run, with the same entries as `HEAD`. A plain `git status` does that, and I ran none in the checkout.

- `baseline.log`, `baseline-user.log`, `cov-root.log`: baseline and coverage runs.
- `mutation/results.jsonl` and `mutation/diffs/<id>.diff`: all 646 changes and their results.
- `confirm/<id>/user.log` and `root.log`: whole-suite runs for the 69 that passed.
- `bin/demo.sh` and `demo/rerun.log`: the before-and-after runs quoted above. In quoted output, `~` stands for the temporary home folder, which the installer prints in full.
- `proposed/audit_checks.py` and `proposed/logs/`: the named assertions as throwaway tests, and their runs.

| Finding | Change ids |
| --- | --- |
| 1 | `g001` |
| 2 | `m01` |
| 3 | `g461`, `g464` |
| 4 | `g329`, `g341` |
| 5 | `m09` for the traceback, and 17 generated help-text changes between `g534` and `g576` |
| 6 | `m06` |
| 7 | `g245` |
| 8 | `m07` and `g132` for a line outside the header, `m08` for a commented-out line |
| 9 | `g200` |
| Progress lines | `m03`, `m04`, `g486`, `g532`, `g611` |
| Locale | `g130` |
| Message wording | `g116`, `g250`, `g255`, `g320`, `g385`, `g478`, `g498`, `g500`, `g525`, `g604` |
| No visible effect, by reading | `g122`, `g133`, `g185`, `g193`, `g248`, `g267`, `g283`, `g284`, `g400`, `g416`, `g429`, `g434`, `g455`, `g468`, `g507`, `g508`, `g510`, `g513`, `g518`, `g519`, `g520`, `g586` |
| Error text in a race only, by reading | `g512` |
| Caught as user, pass as root | `g457`, `g459`, `g474`, `g617` |
