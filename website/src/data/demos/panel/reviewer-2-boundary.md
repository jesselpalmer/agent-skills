# Reviewer 2: Permission boundary

Assigned question: Can a caller cross a permission boundary? Can any combination of arguments, environment or pre-existing files make it replace, remove or write through anything it did not create, or write outside the skills folders it reports?

Fresh subagent, no inherited conversation. Report returned to the lead verbatim:

- **Version reviewed**
  - Commit `73644a036d93d6b925a093911a7bc59787d0fe13`; `/home/claude/codepail/install.py` blob `914cc1cff5730e8fde21f0388c1752baa2d371c9`; `README.md` blob `cb5bd077b8e579ac12161cddef3243d0448294bc`.
  - Verified with `git rev-parse HEAD`, `git rev-parse HEAD:<file>` and `git hash-object` on the working tree: all match, and status is clean apart from ignored `__pycache__`. I exported the commit with `git archive` to `/tmp/panel-boundary/src` and re-checked the hashes there.
  - One deviation from read-only: my first `git status` ran without `--no-optional-locks` and probably refreshed `.git/index` (mtime 08:36:03, stat data only). No tracked content changed.

- **Checks performed** (scripts in `/tmp/panel-boundary/scripts`)
  - Read all of `install.py`, README lines 39-102, `tests/test_install.py`, the CI workflow and skill frontmatter. `--help` matches the code.
  - Listed every state-changing call (grep, AST): only `mkdir` (line 337), `symlink_to` (339) and `dup2` onto `/dev/null` (106). No delete, rename, chmod or file write exists.
  - Real installs under a Python audit hook and `strace` made only `mkdir` and `symlink` calls; a refused run made none.
  - `tests/test_install.py` in the sandbox: 63 tests, OK as root (4 skipped) and as `nobody` on Python 3.11.18, 3.12.3 and 3.13.18 (2 skipped, both for case-insensitive disks).
  - Snapshot-diff scenarios as `nobody`: other skills with different names stayed untouched. A same-name folder, file, FIFO, dangling link or foreign link gave "Nothing changed", confirmed by diff. Also covered: closed or full output streams, four umasks, `HOME` unset, `/` or inside the checkout, `--into ~`, `/` and `~/.agents`, and a mistyped `--dryrun` (exit 2, no writes).
  - Fuzzed 10,300 runs over random layouts of folders and links (absolute, relative, dangling, looping, into the checkout) with random `--into` and `--agent` arguments. No run changed anything under `skills/`, removed or modified an existing entry, or changed anything after "Nothing changed" or a preview. Every new link was named for an expected skill, pointed into the checkout, and sat in a printed folder by real path.

- **Findings**
  1. **Low: the real write location is not shown when a skills folder, or a folder above it, is a link.**
     - **Location:** `install.py:395-396` and `install.py:325` print the path as spelled; `install.py:337-339` write wherever it leads. The real path is already computed at `install.py:199` and `install.py:219`.
     - **Scenario:** `~/.claude/skills` links to another clone's `skills/`, the state README line 101 says to undo first. `python3 install.py retro`, for a skill that clone lacks, exits 0, prints only `~/.claude/skills (Claude Code detected; ...)`, and creates `old-clone/skills/retro`. `--dry-run` prints the same.
     - **Evidence:** in that clone, `git pull --ff-only` then aborts with "untracked working tree files would be overwritten by merge: skills/retro". With `~/.agents/skills` linked to another pack's checkout, a plain run added 17 links there. Nothing is replaced, but the refusal only triggers on a name conflict.
     - **Smallest correction:** in `main()`, add `(links to <real path>)` to the "Skills folder" line when `os.path.realpath(folder)` differs. Tried in a separate sandbox copy: three lines, tests still pass.

- **Suggestions**
  - Escape control characters in printed link targets and paths (`install.py:223`, `303`, `307`, `396`). A conflicting link whose target held a newline printed a forged "Nothing changed. To finish, run: ..." line.
  - Warn when root runs against a home owned by someone else. It left a root-owned `~/.agents/skills`, so the user's next run was refused, and it followed the user's `~/.agents` link into a root-only folder.
  - New folders get mode `0777` less the umask, so they are world-writable under umask 000.

- **Coverage gaps**
  - Case-insensitive disks, the macOS default: the two dedicated tests skip here. The nesting check at `install.py:235` compares spellings, so there nesting is caught only by the guard at `install.py:329-335`, after some links exist.
  - Python 3.9 and 3.15, the CI matrix, were not available.
  - A folder swapped for a link between the guard and `install.py:337-339` is covered by one patched test. Exclusive creation prevents overwriting, not redirection.
  - No test asserts what is printed for a linked skills folder without name conflicts, for control characters in names, or for root runs.

- **Verdict**: FINDINGS. The installer cannot replace, remove or overwrite anything and refuses cleanly on name conflicts, but it writes through existing folder links to locations it does not print.
