# Panel review: `install.py`

**Verdict: FINDINGS.** No reviewer found a way to make the installer replace, remove or change anything it did not create. Six low-severity issues remain. The one that bears on your question: when a skills folder is itself a link, the installer writes new links wherever that link leads and prints only the path as you spelled it.

- **Reviewed version:** `install.py` at commit `73644a0` (blob `914cc1c`), against the `## Install` section of `README.md` at the same commit (blob `cb5bd07`) and the script's `--help` text. All three reviewers confirmed the same commit and blob. The checkout was still at `73644a0` when I reconciled.
- **Scope:** this file at this commit. It is a review of the code, not of a merge.

## Can it replace or remove anything it didn't create?

No, as far as three independent reviews could establish.

- The only calls in the file that change the disk are `mkdir` (`install.py:337`) and an exclusive `symlink_to` (`install.py:339`). There is no delete, rename, chmod or file write.
- Two reviewers traced real runs with `strace`, and one of them also with a Python audit hook. Installs made only `mkdir` and `symlink` calls, and a refused run made none.
- Across 15,450 randomised home folders and 7,000 simultaneous runs, no existing entry was removed or modified, and every "Nothing changed." was true.
- A same-named folder, file, FIFO, dangling link or foreign link stops the run before anything is written.

## Perspectives

| Perspective | Question | Outcome |
| --- | --- | --- |
| General | Does it meet the documented requirements without regressions? | FINDINGS (5 low) |
| Permission boundary | Can a caller make it replace, remove or write through anything it did not create? | FINDINGS (1 low) |
| Failures and races | Which failures or races lack coverage? | FINDINGS (1 low) |

Each reviewer was a fresh subagent with no access to this conversation or to the other reviews.

## Findings

All are low severity. I reproduced 1, 2, 3 and 5 in a sandbox copy with a temporary home, and confirmed 4 and 6 by reading the code and tests.

1. **A linked skills folder is written through without saying where it leads.** `install.py:395-396` prints the folder as spelled, and `install.py:337-339` writes wherever it leads. With `~/.claude/skills` linked to another clone's `skills` folder, `python3 install.py retro` exits 0 and creates `retro` inside that clone. Raised by all three reviewers. Correction: add "(leads to *real path*)" to the "Skills folder" line when the two differ.
2. **An unreadable Antigravity settings folder stops the whole run instead of being skipped.** `install.py:164-167`. With `~/.gemini/antigravity` readable and `~/.gemini/config` unreadable, the run prints "Antigravity detected", then exits 1 with nothing linked. `README.md:60` promises a skip, and without the older folder the same state is skipped. Correction: treat the agent as unreadable when the folder that holds its skills folder is unreadable.
3. **Skill names after an option are rejected.** `install.py:383`. `install.py panel --agent claude deliver` exits 2 with "unrecognized arguments: deliver". Nothing is written. Correction: `parser.parse_intermixed_args()`.
4. **Two runs at once can produce a false "Existing installation".** `install.py:300-309` probes each entry up to three times. A link that another run of the same checkout creates between probes is reported as a conflict. 324 of 7,000 simultaneous runs ended this way. No wrong link was made. Correction: test `os.path.lexists` first, then identity.
5. **The tests read checkout files in the locale's encoding.** `tests/test_install.py:297-299` and seven more lines. Under `LC_ALL=C` without UTF-8 mode, six tests error with `UnicodeDecodeError` on Python 3.13 (the reviewer saw five on 3.12). Correction: pass `encoding="utf-8"`, as `install.py:95` does.
6. **The `--help` text is untested and repeats the agent folders by hand.** `install.py:357-382`. Altered copies with wrong help text passed every test. Correction: build that text from `AGENTS` and add one `--help` test.

## Suggestions, not defects

- Escape control characters in printed paths. A link target containing a newline printed a forged "Nothing changed." line.
- Warn when root runs against another user's home. It left a root-owned `~/.agents/skills` that blocked the user's next run.
- After Ctrl-C, print the "Links made before this remain" line instead of a traceback.
- For a name clash with an unrelated skill, such as `ci` or `release`, mention installing other skills or `--no-detect`.

## Disagreements

None on substance. Two reviewers rated the linked-folder issue a low finding and one listed it as a suggestion. I kept it as a finding, because it is the only case where the installer writes somewhere it does not print.

## What was not verified

- **macOS and case-insensitive disks.** The two tests for them skip on Linux, where every review ran. macOS is a documented platform, so this is the largest gap.
- **Python 3.9 and 3.15**, the versions in the CI matrix. Reviews used 3.11 to 3.13.
- **Which folders each agent reads.** This can't be checked offline.

A clean verdict would need the six findings resolved and a pass on macOS. I changed nothing, and this verdict grants no permission to act.
