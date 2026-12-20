# Reviewer 3: Failures and races

Assigned question: Which failures or races lack coverage? What happens on a partial failure midway, on concurrent runs, or when the filesystem changes between its checks and its writes, and which of those cases do the tests leave unexercised?

Fresh subagent, no inherited conversation. Report returned to the lead verbatim:

- **Version reviewed**
  Commit `73644a036d93d6b925a093911a7bc59787d0fe13`, `install.py` blob `914cc1cff5730e8fde21f0388c1752baa2d371c9`, `README.md` blob `cb5bd077b8e579ac12161cddef3243d0448294bc`. Confirmed with `git rev-parse` and `git hash-object` in `/home/claude/codepail`; the tree was clean. All runs used a `git archive` export in `/tmp/panel-failures/src` with sandbox homes. Nothing was written to the checkout or the real home.

- **Checks performed**
  - Read all of `install.py`, `tests/test_install.py`, README `## Install`, `--help` and `skills/`.
  - Tests: 63 pass as root with 4 skipped. As an unprivileged user on Python 3.11 to 3.13, only the 2 letter-case tests skip. A line tracer showed all 279 executable lines of `install.py` hit.
  - 7,000 simultaneous unmodified runs of one checkout, plus two fixed interleavings.
  - Two checkouts at once, 1,600 rounds: losing runs stopped cleanly, and no skill was linked without its own checkout's prerequisites.
  - A real midway write failure (over-long folder path, unprivileged): exit 1, "Links made before this remain: 4 in …, 3 in …", a prerequisites-first prefix left, rerun resumed, as documented.
  - SIGINT and SIGTERM mid-run: 9 links remained in install order; rerun completed.
  - A file, dangling link or populated folder appearing just before a write was never replaced. A skills folder swapped for a link was caught at the next link.
  - `strace` on a home already holding other skills in all three folders: the only successful disk-changing calls were 51 `symlink`s, and no existing entry changed. With name clashes there were none.
  - Seven one-line mutations of a sandbox copy; the tests caught five.

- **Findings**
  1. **Low. `/home/claude/codepail/install.py:300-309`: a link made by another run during the checks is reported as a conflict.** Each entry is probed up to three times (`isdir`, `islink`, `lexists`). If another run of the same checkout creates the link between two probes, this run exits 1 with "Existing installation at: …/panel, which links to <this checkout>/skills/panel" and advice to move the entry, although the link is correct. `--dry-run` is affected too. The refused run links nothing, so a folder only it was given stays unlinked until a rerun.
     - Evidence: 324 of 7,000 simultaneous runs ended this way (four plain processes: 148 of 1,600; two: 18 of 2,400). Both windows reproduce on demand by holding one run between probes while a second completes. No wrong link was made.
     - Correction: decide absence first with one probe, then identity: `if not os.path.lexists(link):` pending; `elif os.path.isdir(link) and os.path.samefile(link, source):` already linked; otherwise conflict. The exclusive create at line 339 already handles a link that appears later. On a sandbox copy with this change, 0 of 7,000 runs were refused and all tests still pass.

- **Suggestions**
  - The stop message counts links only. Folders the run created remain, and a leftover `~/.claude` or `~/.gemini/config` is later reported as a detected agent.
  - Ctrl-C ends in a traceback without the "Links made…" line.
  - Nothing re-checks the result. When another process deleted and recreated the skills folder mid-run, the run exited 0 with `deliver` linked and `panel` missing.
  - A change between the path check (line 329) and the write (337-339) lets one link through to wherever the folder now leads. It never overwrites; `dir_fd`-relative creation would close it.
  - When a skills folder is itself a link, print where it leads. Links are written there, even into another clone's `skills` folder (confirmed).

- **Coverage gaps**
  - No test runs two installers at once or adds an entry between the probes; the suite passes with either probe order.
  - The path check at line 329 is exercised only before a folder's first link; limiting it to that case passes every test.
  - Write failures are only simulated by patching `Path.symlink_to` and `Path.mkdir`; no real failing call runs end to end.
  - Untested: late files and dangling links, interruption, folders left by a failed run.
  - Under root both permission tests skip.
  - Not verified: macOS and case-insensitive disks (both letter-case tests skipped here), Python 3.9 and 3.14+.

- **Verdict**: FINDINGS. One low-severity race gives a false refusal when runs overlap. In every failure, race and interruption exercised, existing skills were never replaced, moved or removed, so a single run is safe on a machine with other skills.
