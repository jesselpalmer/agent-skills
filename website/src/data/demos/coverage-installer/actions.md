# Actions log: coverage audit of `install.py`

- **User's prompt:** `/coverage Audit only. What could break in install.py without failing a test?`
- **Skill file:** `/home/claude/codepail/skills/coverage/SKILL.md`
- **`git -C /home/claude/codepail rev-parse HEAD`:** `73644a036d93d6b925a093911a7bc59787d0fe13`
- **Date:** 2026-12-20
- **Model:** Claude Fable 5.2 (`claude-fable-5-2`), as named in this session's system information.

Entries are in the order they ran. Shell commands are verbatim. File reads and writes made with the editor's file tools are listed as such. Helper files written under `/tmp/coverage-demo` are reproduced in the appendix.

## Notes that apply to the whole run

- **Other skills.** No other skill's `SKILL.md` was read. The request is a read-only audit of one file, and step 4 of the coverage skill covers ranking, so its route table (triage, deliver, coordinate, panel, ci, wrap) was not needed. Entry 59 is a text search that printed one line from several other `SKILL.md` files, each naming `install.py`. Entries 48 and 76 printed the `workflow-version` line of `skills/panel/SKILL.md` from a temporary copy. Entry 13 read `skills/prune/scripts/delete_local.py`, a script the test suite executes, because the skill says to inspect what will run before running it.
- **The real checkout.** No command of mine wrote into `/home/claude/codepail`. One thing changed there that I cannot attribute: `.git/index` (and the `.git` folder entry) carry the time 08:36:03, later than the 08:31 shown by entry 2. Entry 56 looks into it. A plain `git status` rewrites the index that way, and I ran none there. Every `git status` I ran used `--no-optional-locks`, which leaves the index alone (entry 56). The index entries equal `HEAD`'s tree, `git status` is clean, and no other file changed. Two other runs have output folders beside this one (entry 90), so the rewrite may be theirs. I could not confirm that.
- **The real home folder.** Tests and installer runs happened only inside a private mount namespace with `/root` hidden behind an empty folder, `/home/claude` read-only, and `HOME` and `TMPDIR` under `/tmp/coverage-demo`. `/root/.agents` and `/root/.gemini` do not exist. `/root/.claude/skills` was last changed at 08:24, before this run, and holds no installer links (entry 66).
- **Coverage tool.** One attempt was needed (entry 20).
- **This log.** Entries 1 to 66 were written down at 09:35 from the session's own record, after they had run. The earlier part of that record was then summarized, and no transcript is kept on disk (entries 68 and 69), so their command text could not be compared with a recording afterwards. Entries 70 to 96 re-check the numbers and quotations against the saved files and add the checks that followed.

## Log

**1.** Read tool: `/home/claude/codepail/skills/coverage/SKILL.md` (whole file).
Established the instructions: audits are read-only, checks run in a disposable copy, and steps 1 to 4 under "Find failures the suite would miss" apply.

**2.**

~~~~sh
git -C /home/claude/codepail rev-parse HEAD; echo "exit=$?"; ls -la /home/claude/codepail; ls -la /home/claude/work/demo-runs/ 2>&1 | head -50
~~~~

HEAD is `73644a036d93d6b925a093911a7bc59787d0fe13`. The listing shows `.git` last changed at 08:31 and existing `__pycache__` folders from 08:34.

**3.**

~~~~sh
whoami; id -u; git --no-optional-locks -C /home/claude/codepail status --short --branch --ignored; echo "status-exit=$?"; git --no-optional-locks -C /home/claude/codepail log --oneline -n 12; echo; git --no-optional-locks -C /home/claude/codepail branch -a -vv; echo; git --no-optional-locks -C /home/claude/codepail remote -v
~~~~

I am root. `main` equals `origin/main`, there are no local changes, and only `__pycache__/` and `tests/__pycache__/` are ignored.

**4.** Read tool: `/home/claude/codepail/install.py` (whole file, 413 lines).
Established what the installer does and which comments document past regressions.

**5.**

~~~~sh
cd /home/claude/codepail && git --no-optional-locks ls-files | grep -v '^skills/' ; echo ---; git --no-optional-locks ls-files | grep -c '^skills/'; echo ---; wc -l install.py tests/*.py tests/*/* 2>/dev/null; echo ---; ls -la tests tests/* .github .github/*; echo ---; cat .gitignore; echo ---; cat .git-blame-ignore-revs
~~~~

Tracked files outside `skills/` are the installer, three test modules, scenario documents, README, `pyproject.toml`, `uv.lock` and two workflows. No coverage settings file is tracked.

**6.** Read tool: `/home/claude/codepail/pyproject.toml`.
No coverage settings or coverage dependency. The `test` group holds only PyYAML.

**7.** Read tool: `/home/claude/codepail/.github/workflows/ci.yml` and `/home/claude/codepail/.github/workflows/release.yml`.
CI runs `python -m unittest discover -s tests -v` on Ubuntu and macOS with Python 3.9 and 3.15 and `REQUIRE_PYYAML=1`. The release workflow does not run the installer.

**8.**

~~~~sh
cd /home/claude/codepail && grep -n -i -E 'unittest|pytest|coverage|install\.py|uv run|uv sync|--dry-run|--into|--agent|--no-detect|ruff|test' README.md | cut -c1-260
~~~~

Located the README's test command (line 223) and the installer's documented behaviour (lines 41 to 64).

**9.** Read tool: `/home/claude/codepail/README.md`, lines 36 to 105 and 193 to 242.
Established the installer's stated contract (lines 60, 62, 64) and the test instructions.

**10.** Read tool: `/home/claude/codepail/tests/test_install.py` (whole file, in three parts).
Established what each installer test sets up and asserts.

**11.** Read tool: `/home/claude/codepail/tests/test_skills.py` and `/home/claude/codepail/tests/test_prune.py`.
Neither imports nor runs `install.py`. `test_prune.py` runs `git` and `skills/prune/scripts/delete_local.py` in temporary repositories.

**12.**

~~~~sh
cd /home/claude/codepail && wc -l skills/prune/scripts/delete_local.py && grep -n -E '^(import|from) |subprocess|os\.(system|remove|unlink|rmdir|environ)|shutil|open\(|urllib|socket|http|requests' skills/prune/scripts/delete_local.py
~~~~

The helper that `test_prune.py` executes is 77 lines and only starts `git`.

~~~~sh
cd /home/claude/codepail && grep -n -i 'install' tests/test_skills.py tests/test_prune.py; echo "grep-exit=$?"; ls -la /home/claude/codepail/__pycache__; ls -la ~/.ccr/ 2>/dev/null | head; echo; env | grep -i -E '^(HOME|TMPDIR|PYTHON|UV_|PIP_|HTTPS?_PROXY|NO_PROXY|REQUIRE_PYYAML|GIT_|SSL_CERT|REQUESTS_CA)' | sed -E 's#(://)[^@/]*@#\1<redacted>@#'; echo; which python3 uv git; python3 --version; uv --version; git --version
~~~~

Confirmed the other two test modules do not reference the installer. Python 3.13.18, uv 0.11.32, git 2.43.0. `git` on `PATH` is a wrapper supplied by the harness.

**13.** Read tool: `/home/claude/codepail/skills/prune/scripts/delete_local.py`.
Inspected before execution: it deletes a branch in the current repository through `git`, with no network or home-folder access.

**14.**

~~~~sh
ls -la /tmp/coverage-demo 2>&1 | head -20; echo "---"; du -sh /home/claude/codepail/.git /home/claude/codepail/skills /home/claude/codepail/tests 2>/dev/null; echo "---"; which unshare bwrap proot chroot 2>&1; echo "---"; unshare -m true; echo "unshare-exit=$?"; echo "---"; df -h /tmp | tail -1; nproc
~~~~

`/tmp/coverage-demo` did not exist. A private mount namespace is available. Four CPUs.

**15.**

~~~~sh
mkdir -p /tmp/coverage-demo/home /tmp/coverage-demo/tmp /tmp/coverage-demo/fake-root /tmp/coverage-demo/bin && unshare -m sh -c 'mount --bind /tmp/coverage-demo/fake-root /root && mount --bind /home/claude /home/claude && mount -o remount,bind,ro /home/claude && echo "inside: root-home entries=$(ls -A /root | wc -l)"; touch /home/claude/codepail/.write-probe 2>&1; echo "write-probe-exit=$?"; /usr/bin/git --version; /usr/local/bin/python3 -c "import pwd,os;print(pwd.getpwuid(os.getuid()).pw_dir)"'; echo "outside: root-home entries=$(ls -A /root | wc -l)"; ls /home/claude/codepail/.write-probe 2>&1
~~~~

Inside the namespace `/root` is empty and the checkout is read-only: the probe failed with `Read-only file system` and no file exists afterwards. A mistake of mine: the `touch` followed a `;`, not `&&`, so it would also have run if a mount had failed. It wrote nothing.

**16.** Write tool: `/tmp/coverage-demo/bin/sandbox.sh` (appendix).
A wrapper that runs a command as root in that namespace with a clean environment and stops if a mount fails.

**17.**

~~~~sh
chmod +x /tmp/coverage-demo/bin/sandbox.sh && cp -R /home/claude/codepail /tmp/coverage-demo/copy && find /tmp/coverage-demo/copy -name __pycache__ -type d -prune -exec rm -rf {} + && diff -r --exclude=__pycache__ /home/claude/codepail /tmp/coverage-demo/copy; echo "diff-exit=$?"; git --no-optional-locks -C /tmp/coverage-demo/copy status --short --ignored; echo "copy-status-exit=$?"; git -C /tmp/coverage-demo/copy rev-parse HEAD; sha256sum /home/claude/codepail/install.py /tmp/coverage-demo/copy/install.py
~~~~

Made the disposable copy and removed its bytecode caches. It is identical to the checkout, clean, and at the same commit.

**18.**

~~~~sh
cd /tmp/coverage-demo && ( time /tmp/coverage-demo/bin/sandbox.sh /tmp/coverage-demo/copy python3 -m unittest discover -s tests -v ) > /tmp/coverage-demo/baseline.log 2>&1; echo "exit=$?"; tail -n 12 /tmp/coverage-demo/baseline.log; echo "--- non-ok lines:"; grep -n -E ' \.\.\. ' /tmp/coverage-demo/baseline.log | grep -v -E '\.\.\. ok$' ; echo "--- counts:"; grep -c -E '\.\.\. ok$' /tmp/coverage-demo/baseline.log; grep -c -E '\.\.\. skipped' /tmp/coverage-demo/baseline.log; echo "--- leftovers:"; ls -A /tmp/coverage-demo/home /tmp/coverage-demo/fake-root /tmp/coverage-demo/tmp | head
~~~~

Baseline as root: 82 tests, OK, 6 skipped (2 need a case-insensitive disk, 2 skip for root, 2 in `test_prune.py` skip with `Git lacks configured hooks`), 8.2 seconds. Nothing was left in the sandbox home folders.

**19.**

~~~~sh
grep -n 'test_frontmatter_matches_a_yaml_parser' /tmp/coverage-demo/baseline.log; python3 -c "import yaml; print('yaml', yaml.__version__, yaml.__file__)"; python3 -c "import coverage; print('coverage', coverage.__version__, coverage.__file__)"; echo "coverage-import-exit=$?"; python3 -m pip --version 2>&1 | head -2; which coverage coverage3 pytest 2>&1; uname -r; id nobody; which setpriv runuser su 2>&1
~~~~

The PyYAML check ran in the baseline. No coverage tool is installed. A `nobody` user and `setpriv` are available for an unprivileged run.

**20.**

~~~~sh
cd /tmp/coverage-demo && export UV_CACHE_DIR=/tmp/coverage-demo/uv-cache && uv venv --python /usr/local/bin/python3 /tmp/coverage-demo/venv 2>&1 | tail -5; echo "venv-exit=$?"; uv pip install --python /tmp/coverage-demo/venv/bin/python coverage 2>&1 | tail -15; echo "install-exit=${PIPESTATUS[0]}"; /tmp/coverage-demo/venv/bin/python -c "import coverage; print('coverage', coverage.__version__)"; echo "import-exit=$?"
~~~~

Attempt 1 of 2 to obtain a coverage tool succeeded: coverage.py 7.18.0 in a throwaway environment outside the checkout.

**21.**

~~~~sh
readlink -f /usr/local/bin/python3; readlink -f /tmp/coverage-demo/venv/bin/python; /tmp/coverage-demo/bin/sandbox.sh /tmp/coverage-demo python3 -c "import yaml, sys; print('yaml in sandbox:', yaml.__version__, yaml.__file__); print(sys.prefix)"; /tmp/coverage-demo/bin/sandbox.sh /tmp/coverage-demo /tmp/coverage-demo/venv/bin/python -c "import coverage, sys; print('coverage in sandbox:', coverage.__version__, coverage.__file__)"; /tmp/coverage-demo/bin/sandbox.sh /tmp/coverage-demo /tmp/coverage-demo/venv/bin/python -c "import yaml" 2>&1 | tail -1; ls /tmp/coverage-demo/venv/lib/python3.13/site-packages/
~~~~

Both interpreters are `/usr/local/bin/python3.13`. Inside the sandbox PyYAML 6.0.1 comes from `/usr/lib/python3/dist-packages`. The throwaway environment lacks PyYAML and ships coverage's `a1_coverage.pth`.

**22.**

~~~~sh
cat /tmp/coverage-demo/venv/lib/python3.13/site-packages/a1_coverage.pth; echo; echo ---; grep -n -A28 '^def process_startup' /tmp/coverage-demo/venv/lib/python3.13/site-packages/coverage/control.py | head -80
~~~~

Setting `COVERAGE_PROCESS_START` starts measurement in every Python process of that environment, so the installer subprocesses the tests start can be measured.

**23.** Write tool: `/tmp/coverage-demo/coveragerc` (appendix).
Line and branch measurement of `install.py` only, with the copies under each test's temporary home mapped back onto one file.

**24.**

~~~~sh
grep -n -A2 '^name = "pyyaml"' /home/claude/codepail/uv.lock | head -5; cd /tmp/coverage-demo && UV_CACHE_DIR=/tmp/coverage-demo/uv-cache uv pip install --python /tmp/coverage-demo/venv/bin/python 'pyyaml==6.0.3' 2>&1 | tail -4; echo "install-exit=${PIPESTATUS[0]}"
~~~~

Added the project's optional test dependency so the measured run selects the same tests. I typed the version before seeing the lock file's output. It matched the pin, 6.0.3.

**25.**

~~~~sh
mkdir -p /tmp/coverage-demo/covdata && cd /tmp/coverage-demo && /tmp/coverage-demo/bin/sandbox.sh /tmp/coverage-demo/copy env COVERAGE_PROCESS_START=/tmp/coverage-demo/coveragerc /tmp/coverage-demo/venv/bin/python -m unittest discover -s tests -v > /tmp/coverage-demo/cov-root.log 2>&1; echo "exit=$?"; tail -n 4 /tmp/coverage-demo/cov-root.log; grep -E ' \.\.\. ' /tmp/coverage-demo/cov-root.log | grep -v -E '\.\.\. ok$'; ls /tmp/coverage-demo/covdata | wc -l; ls -A /tmp/coverage-demo/home /tmp/coverage-demo/fake-root /tmp/coverage-demo/tmp
~~~~

The measured run matches the baseline: 82 tests, OK, 6 skipped. Dead end: `ls` without `-A` counted 0 data files because their names start with a dot.

**26.**

~~~~sh
ls -A /tmp/coverage-demo/covdata | wc -l; ls -A /tmp/coverage-demo/covdata | head -3; cd /tmp/coverage-demo && cp -R covdata covdata-root-raw && /tmp/coverage-demo/venv/bin/python -m coverage combine --rcfile=/tmp/coverage-demo/coveragerc 2>&1 | tail -3; ls -A /tmp/coverage-demo/covdata; /tmp/coverage-demo/venv/bin/python -m coverage report --rcfile=/tmp/coverage-demo/coveragerc 2>&1
~~~~

166 data files combined. `install.py`: 229 statements, 0 missed, 100 branches, 0 partial, 100%.

**27.** Write tool: `/tmp/coverage-demo/bin/sandbox-user.sh` (appendix).
The same wrapper, but the command runs as `nobody`.

**28.**

~~~~sh
chmod +x /tmp/coverage-demo/bin/sandbox-user.sh && chmod 1777 /tmp/coverage-demo/tmp && /tmp/coverage-demo/bin/sandbox-user.sh /tmp/coverage-demo sh -c 'id; python3 -c "import os,pwd; print(pwd.getpwuid(os.getuid()).pw_dir)"; touch /tmp/coverage-demo/copy/probe 2>&1; ls -A /root | wc -l' ; cd /tmp/coverage-demo && ( time /tmp/coverage-demo/bin/sandbox-user.sh /tmp/coverage-demo/copy python3 -m unittest discover -s tests -v ) > /tmp/coverage-demo/baseline-user.log 2>&1; echo "exit=$?"; tail -n 8 /tmp/coverage-demo/baseline-user.log; grep -E ' \.\.\. ' /tmp/coverage-demo/baseline-user.log | grep -v -E '\.\.\. ok$'; ls -A /tmp/coverage-demo/home /tmp/coverage-demo/fake-root /tmp/coverage-demo/tmp; ls /tmp/coverage-demo/copy/probe 2>&1
~~~~

Baseline as an unprivileged user: 82 tests, OK, 4 skipped. The two permission tests that skip for root ran and passed.

**29.**

~~~~sh
mkdir -p /tmp/coverage-demo/ci && which chattr lsattr; unshare -m /bin/sh -c 'set -eu; mount -t tmpfs -o casefold tmpfs /tmp/coverage-demo/ci; mkdir /tmp/coverage-demo/ci/t; chattr +F /tmp/coverage-demo/ci/t; lsattr -d /tmp/coverage-demo/ci/t; mkdir /tmp/coverage-demo/ci/t/Abc; ls -d /tmp/coverage-demo/ci/t/ABC && echo CASE-INSENSITIVE; mkdir /tmp/coverage-demo/ci/t/Abc/sub; touch /tmp/coverage-demo/ci/t/Abc/sub/File; ls /tmp/coverage-demo/ci/t/abc/SUB/file && echo INHERITED; ln -s /tmp/coverage-demo/ci/t/Abc /tmp/coverage-demo/ci/t/link && ls /tmp/coverage-demo/ci/t/LINK/ && echo SYMLINKS-OK'; echo "probe-exit=$?"; ls -A /tmp/coverage-demo/ci
~~~~

Dead end: a case-insensitive tmpfs cannot be mounted here (`wrong fs type, bad option`).

**30.**

~~~~sh
grep -c . /proc/filesystems; grep -E 'ext4|vfat|exfat|hfs|apfs|ntfs|tmpfs' /proc/filesystems; ls /dev/loop* 2>&1 | head -3; ls /sys/fs/ext4/features/ 2>/dev/null | tr '\n' ' '; echo; zcat /proc/config.gz 2>/dev/null | grep -E 'CONFIG_UNICODE|CONFIG_TMPFS' | head
~~~~

The kernel is built without `CONFIG_UNICODE`, so the two tests that need a case-insensitive disk cannot run here. I stopped trying.

**31.**

~~~~sh
cd /tmp/coverage-demo && LC_ALL=C grep -n -P '[^\x00-\x7F]' copy/install.py | head -5; echo "non-ascii-grep-exit=$?"; grep -n -i -E 'help|usage' copy/tests/test_install.py | head -20; ( time /tmp/coverage-demo/bin/sandbox-user.sh /tmp/coverage-demo/copy python3 -m unittest discover -s tests -p 'test_install.py' ) 2>&1 | tail -8
~~~~

`install.py` is plain ASCII (no lines printed; the echoed status is `head`'s, not `grep`'s). No test runs `--help`. `tests/test_install.py` alone as an unprivileged user: 63 tests, OK, 2 skipped, 7.0 seconds.

**32.** Write tool: `/tmp/coverage-demo/bin/mutate.py` (appendix shows its final form).
Generates single-change variants of `install.py` and runs the installer tests against each, as `nobody` in the sandbox, in four worker copies.

**33.**

~~~~sh
cd /tmp/coverage-demo && python3 -B bin/mutate.py list > mutation-list.txt 2>&1; echo "exit=$?"; tail -1 mutation-list.txt; awk '{print $3}' mutation-list.txt | sort | uniq -c | sort -rn; echo; sed -n '1,40p' mutation-list.txt | cut -c1-200
~~~~

637 variants generated.

**34.**

~~~~sh
cd /tmp/coverage-demo && grep -v -E '^g0(0[3-9]|1[0-9]) ' mutation-list.txt | sed -n '95,330p' | cut -c1-230
~~~~

Reviewed a sample before running anything. The variants that change the home-folder lookup (`install.py:132-137`) can at worst point at `/nonexistent` for `nobody`, which that user cannot write to.

**35.** Edit tool: `/tmp/coverage-demo/bin/mutate.py`, so a worker stops the whole run if the unchanged copy fails. Write tool: `/tmp/coverage-demo/manual.json` (appendix), nine hand-written variants.

**36.** Started in the background:

~~~~sh
cd /tmp/coverage-demo && python3 -B bin/mutate.py list --manual manual.json | tail -12 | cut -c1-220 && python3 -B bin/mutate.py run --manual manual.json > /tmp/coverage-demo/mutation-run.log 2>&1; echo "driver-exit=$?" >> /tmp/coverage-demo/mutation-run.log
~~~~

Ran all 646 variants against `tests/test_install.py` with fail-fast. Finished in 696 seconds (entries 38 to 42).

**37.**

~~~~sh
cd /tmp/coverage-demo && /tmp/coverage-demo/venv/bin/python - <<'EOF'
import collections, glob, re
from coverage import CoverageData
kinds = collections.Counter()
for name in glob.glob("/tmp/coverage-demo/covdata-root-raw/.coverage.*"):
    data = CoverageData(basename=name)
    data.read()
    for measured in data.measured_files():
        kinds[re.sub(r"/tmp[A-Za-z0-9_]+/", "/<temp home>/", measured)] += 1
for path, count in sorted(kinds.items()):
    print(count, path)
print("data files:", len(glob.glob("/tmp/coverage-demo/covdata-root-raw/.coverage.*")))
EOF
~~~~

The coverage figure includes the test process (1 data file) and 156 installer subprocesses (153 + 2 + 1 by copy location).

**38.**

~~~~sh
sleep 240; cd /tmp/coverage-demo && cat mutation-run.log | cut -c1-200 | tail -5; wc -l < mutation/results.jsonl; python3 -B - <<'EOF'
import json, collections
rows = [json.loads(l) for l in open("/tmp/coverage-demo/mutation/results.jsonl")]
print(collections.Counter(r["status"] for r in rows))
print("polluted:", sum(r["polluted"] for r in rows))
print("avg seconds:", round(sum(r["seconds"] for r in rows)/len(rows), 1))
EOF
~~~~

Progress: 342 done, 324 caught, 18 passed.

**39.**

~~~~sh
sleep 200; cd /tmp/coverage-demo && cat mutation-run.log | cut -c1-300 | tail -5; wc -l < mutation/results.jsonl
~~~~

Progress: 499 done.

**40.**

~~~~sh
sleep 150; cd /tmp/coverage-demo && cat mutation-run.log | cut -c1-300 | tail -5; wc -l < mutation/results.jsonl
~~~~

Progress: 578 done.

**41.**

~~~~sh
sleep 170; cd /tmp/coverage-demo && cat mutation-run.log | cut -c1-300 | tail -5; wc -l < mutation/results.jsonl
~~~~

Finished: `Ran 646 variants in 696s`.

**42.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF'
import json, collections
rows = [json.loads(l) for l in open("/tmp/coverage-demo/mutation/results.jsonl")]
print(len(rows), collections.Counter(r["status"] for r in rows))
print("polluted:", [r["id"] for r in rows if r["polluted"]])
print("timeouts:", [r["id"] for r in rows if r["status"] == "timeout"])
by = collections.Counter((r["op"], r["status"]) for r in rows)
for (op, status), n in sorted(by.items()):
    print(f"  {op:18} {status:9} {n}")
print()
rows.sort(key=lambda r: (r["line"], r["id"]))
for r in rows:
    if r["status"] == "survived":
        print(f'{r["id"]} L{r["line"]} {r["op"]}: {r["old"][:110]!r} -> {r["new"][:110]!r} | {r["note"][:80]}')
EOF
~~~~

646 variants: 577 failed a test, 69 passed, none timed out, none wrote into a worker copy. Listed the 69.

**43.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF'
import re
from pathlib import Path
path = Path("/tmp/coverage-demo/bin/mutate.py")
text = path.read_text()
old_out = 'OUT = BASE / "mutation"\nWORKERS = BASE / "workers"\n'
new_out = 'OUT = Path(os.environ.get("MUTATE_OUT", BASE / "mutation"))\nWORKERS = Path(os.environ.get("MUTATE_WORKERS", BASE / "workers"))\n'
assert text.count(old_out) == 1
path.write_text(text.replace(old_out, new_out))
EOF
python3 -B - <<'EOF' > /tmp/coverage-demo/killed-ids.txt
import json
rows = [json.loads(l) for l in open("/tmp/coverage-demo/mutation/results.jsonl")]
print(" ".join(r["id"] for r in rows if r["status"] == "killed"))
EOF
wc -w < /tmp/coverage-demo/killed-ids.txt; grep -n 'MUTATE_' /tmp/coverage-demo/bin/mutate.py
~~~~

Let the runner write to a second results folder and listed the 577 caught variants, to rerun them.

**44.** Started in the background:

~~~~sh
cd /tmp/coverage-demo && MUTATE_OUT=/tmp/coverage-demo/mutation-rerun MUTATE_WORKERS=/tmp/coverage-demo/workers-rerun python3 -B bin/mutate.py run --manual manual.json $(cat /tmp/coverage-demo/killed-ids.txt) > /tmp/coverage-demo/mutation-rerun.log 2>&1; echo "driver-exit=$?" >> /tmp/coverage-demo/mutation-rerun.log
~~~~

Second run of the 577 caught variants, to check the result is stable. Finished in 282 seconds (entry 52).

**45.** Write tool: `/tmp/coverage-demo/bin/demo.sh` (appendix).
Runs the unchanged installer and one variant side by side in new temporary homes.

**46.**

~~~~sh
cd /tmp/coverage-demo && mkdir -p demo/checkouts && for v in orig g001 g461 m01 m06 g329 g245 m07 g200 g130 m09 m03 m04; do rm -rf demo/checkouts/$v && mkdir demo/checkouts/$v && cp -R copy/skills copy/README.md copy/install.py demo/checkouts/$v/ && if [ "$v" != orig ]; then cp mutation/src/$v.py demo/checkouts/$v/install.py; fi; done; for v in g001 g461 m01 m06 g329 g245 m07 g200 g130 m09 m03 m04; do echo "##### $v"; diff -U0 demo/checkouts/orig/install.py demo/checkouts/$v/install.py | tail -n +3; done; cat mutation-rerun.log | tail -2; wc -l < mutation-rerun/results.jsonl
~~~~

Built one unchanged checkout and one per selected variant, and printed each variant's one-line change.

**47.**

~~~~sh
cd /tmp/coverage-demo && chmod +x bin/demo.sh && for s in symlinked-path readonly-folder agent-all; do /tmp/coverage-demo/bin/sandbox-user.sh /tmp/coverage-demo bash bin/demo.sh $s 2>&1 | sed -e 's#/tmp/coverage-demo/demo/checkouts/#<checkouts>/#g'; done
~~~~

Seen side by side: through a symlinked path `g001` refuses with `Expected a regular file in this checkout at …` while the original links. With a read-only `~/.claude/skills`, `g461` makes one link and then fails while the original refuses with `Nothing changed.` With `--agent all`, `m01` skips `~/.claude/skills` and exits 0.

**48.**

~~~~sh
cd /tmp/coverage-demo && for s in nested-via-link skill-md-link dot-dot-into version-in-body; do /tmp/coverage-demo/bin/sandbox-user.sh /tmp/coverage-demo bash bin/demo.sh $s 2>&1 | sed -e 's#/tmp/coverage-demo/demo/checkouts/#<checkouts>/#g'; done
~~~~

Seen side by side: `m06` accepts a folder nested through a symlink, and stops midway with two links for `~/shared/panel/extra`. `g329` installs a skill whose `SKILL.md` is a symlink and reports a missing one as `[Errno 2]`. `g245` puts `--into ~/x/../other/skills` under the symlink's target. `m07` accepts a version line that is only in the body.

**49.**

~~~~sh
cd /tmp/coverage-demo && for s in unreadable-only locale help preview; do /tmp/coverage-demo/bin/sandbox-user.sh /tmp/coverage-demo bash bin/demo.sh $s 2>&1 | sed -e 's#/tmp/coverage-demo/demo/checkouts/#<checkouts>/#g'; done; tail -2 mutation-rerun.log; wc -l < mutation-rerun/results.jsonl
~~~~

Seen side by side: `g200` treats a mode-300 `~/.claude` as detected. `g130` fails under an ASCII locale with `Cannot read … as UTF-8`. `m09` makes `--help` end in a `ValueError` traceback with exit status 1. `m03` and `m04` print the link as its own source.

**50.**

~~~~sh
cd /tmp/coverage-demo && tail -3 mutation-rerun.log; wc -l < mutation-rerun/results.jsonl; python3 -B - <<'EOF'
import json, collections
rows = [json.loads(l) for l in open("/tmp/coverage-demo/mutation-rerun/results.jsonl")]
print(collections.Counter(r["status"] for r in rows))
print("avg seconds:", round(sum(r["seconds"] for r in rows)/len(rows), 1), "max:", max(r["seconds"] for r in rows))
print([ (r["id"], r["seconds"]) for r in rows if r["seconds"] > 15][:20])
print("survived now:", [r["id"] for r in rows if r["status"] != "killed"])
EOF
ps aux | grep -c '[u]nittest discover'; uptime
~~~~

Dead end: I thought the rerun had stalled. It had not: 324 done, all caught again.

~~~~sh
cd /tmp/coverage-demo && ls -l --time-style=full-iso mutation-rerun.log mutation-rerun/results.jsonl | awk '{print $6, $7, $9}'; ls -lt --time-style=full-iso mutation-rerun/diffs | tail -1 | awk '{print $6, $7, $9}'; date; wc -l < mutation-rerun/results.jsonl
~~~~

The rerun had started at 09:07:43 and was on pace. I had misjudged the elapsed time.

**51.** Write tool: `/tmp/coverage-demo/bin/confirm.py` (appendix).
Runs the project's whole test command against chosen variants, once as `nobody` and once as root, each in a fresh copy.

~~~~sh
sleep 100; cd /tmp/coverage-demo && tail -2 mutation-rerun.log; wc -l < mutation-rerun/results.jsonl
~~~~

Rerun progress: 572 of 577.

**52.**

~~~~sh
sleep 20; cd /tmp/coverage-demo && tail -2 mutation-rerun.log; python3 -B - <<'EOF'
import json, collections
first = {r["id"]: r for r in map(json.loads, open("/tmp/coverage-demo/mutation/results.jsonl"))}
again = {r["id"]: r for r in map(json.loads, open("/tmp/coverage-demo/mutation-rerun/results.jsonl"))}
print(len(again), collections.Counter(r["status"] for r in again.values()))
print("changed verdict:", [i for i, r in again.items() if r["status"] != first[i]["status"]])
print("different first failing test:", sum(1 for i, r in again.items() if r["first"] != first[i]["first"]))
print("polluted:", [i for i, r in again.items() if r["polluted"]])
EOF
~~~~

All 577 were caught again. 14 reported a different first failure line.

**53.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF'
import json, re
first = {r["id"]: r for r in map(json.loads, open("/tmp/coverage-demo/mutation/results.jsonl"))}
again = {r["id"]: r for r in map(json.loads, open("/tmp/coverage-demo/mutation-rerun/results.jsonl"))}
norm = lambda s: re.sub(r"tmp[A-Za-z0-9_]{8}", "tmpX", s)
left = [i for i, r in again.items() if norm(r["first"]) != norm(first[i]["first"])]
print("still different after ignoring temp folder names:", left)
for i in left[:5]:
    print(i, "|", first[i]["first"][:150], "|", again[i]["first"][:150])
EOF
python3 -B bin/confirm.py > /tmp/coverage-demo/confirm.log 2>&1; echo "confirm-exit=$?"; wc -l < /tmp/coverage-demo/confirm.log; awk '{print $2, $3, $4, $5, $6, $7}' /tmp/coverage-demo/confirm.log | sort | uniq -c
~~~~

Those 14 differ only in temporary folder names. All 69 passing variants also pass the whole documented command: 69 times `82 tests, OK (skipped=4)` as user and 69 times `82 tests, OK (skipped=6)` as root.

**54.**

~~~~sh
cd /tmp/coverage-demo/copy && grep -n -E 'SKILLS = |header = file|workflow-version: "\(|os\.R_OK \| os\.X_OK|os\.path\.abspath\(Path\(value\)|other_real in real\.parents|files = \[source|realpath\(file\) != str\(file\)|current = workflow_version|nearest = next|os\.W_OK \| os\.X_OK|say\("Would link"|say\("Linked"|now != planned|requested = list|"--into",|parser = argparse|args = parser\.parse_args|Resolve \.\. by name' install.py; echo ---; grep -n -E 'self\.home = Path|"install\.py"\), \*args|def assertLine|def test_invalid_or_missing_dependency|def test_unreadable_or_unversioned|def test_skill_file_that_cannot|def test_deliver_preflights|def test_undetected_agents|"--agent", "all"|def test_invalid_extra_folders|is inside \{self\.dest\}|"--into", "/"|def test_dot_dot_in_an_extra|def test_folder_that_would_pass|def test_unreadable_settings_folder|def test_permission_checks_do_not|def test_unwritable_agent_folder|def test_dot_dot_in_the_home|def test_preview_covers|skipIf|assertIn\("deliver/SKILL.md"|claude\.chmod\(0o555\)|mode & os\.X_OK' tests/test_install.py
~~~~

Pinned the line numbers cited in the report.

**55.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF' > /tmp/coverage-demo/root-only-ids.txt
import json
rows = [json.loads(l) for l in open("/tmp/coverage-demo/mutation/results.jsonl")]
names = ("test_unreadable_settings_folder_is_skipped_with_a_note", "test_unwritable_agent_folder_writes_nothing")
print(" ".join(r["id"] for r in rows if r["status"] == "killed" and any(n in r["first"] for n in names)))
EOF
cat /tmp/coverage-demo/root-only-ids.txt; python3 -B bin/confirm.py $(cat /tmp/coverage-demo/root-only-ids.txt) > /tmp/coverage-demo/confirm-root-only.log 2>&1; echo "exit=$?"; cut -c1-260 /tmp/coverage-demo/confirm-root-only.log
~~~~

Four caught variants (`g457`, `g459`, `g474`, `g617`) fail only a test that skips for root. Each fails the whole suite as user and passes it as root. Side effect: this run replaced `confirm/results.json` from entry 53. `confirm.log` and the per-variant logs remain.

~~~~sh
cd /tmp/coverage-demo && for v in g457 g459 g474 g617; do echo "##### $v"; tail -n +3 mutation/diffs/$v.diff; done
~~~~

They change `install.py:318` (twice), `:320` and `:399`.

**56.**

~~~~sh
date; git --no-optional-locks -C /home/claude/codepail status --short --branch --ignored; git -C /home/claude/codepail rev-parse HEAD; echo "--- files in the checkout changed after 08:35 today:"; find /home/claude/codepail -newermt '2026-12-20 08:35:00' | head; echo "--- compare checkout with the untouched copy:"; diff -r --exclude=__pycache__ /home/claude/codepail /tmp/coverage-demo/copy; echo "diff-exit=$?"; sha256sum /home/claude/codepail/install.py; echo "--- real home:"; ls -d /root/.agents /root/.claude/skills /root/.gemini 2>&1; echo "--- sandbox home folders:"; ls -A /tmp/coverage-demo/home /tmp/coverage-demo/fake-root; echo "--- output folder:"; ls -la /home/claude/work/demo-runs/coverage-install/
~~~~

The checkout is clean at the same commit and identical to the copy, and the sandbox home folders are empty. Unexpected: `.git` and `.git/index` in the real checkout are newer than 08:35.

~~~~sh
stat -c '%y %n' /home/claude/codepail/.git/index /home/claude/codepail/.git /home/claude/codepail/.git/HEAD /home/claude/codepail/.git/ORIG_HEAD /home/claude/codepail/.git/FETCH_HEAD 2>&1; ls -la --time-style=full-iso /home/claude/codepail/.git | awk '{print $6, $7, $9}' | sort | tail -6; stat -c '%y %n' /tmp/coverage-demo/copy/.git/index /tmp/coverage-demo/bin/sandbox.sh /tmp/coverage-demo/baseline.log; cat /root/.claude/rm-guard/3b000505e103d34c915bc294f7c238b0/git 2>/dev/null | head -40
~~~~

The index was rewritten once, at 08:36:03, before the copy was made at 08:39. The `git` on `PATH` is a harness wrapper that runs read commands on a copy of the index.

~~~~sh
sed -n '40,140p' /root/.claude/rm-guard/3b000505e103d34c915bc294f7c238b0/git
~~~~

~~~~sh
sed -n '140,260p' /root/.claude/rm-guard/3b000505e103d34c915bc294f7c238b0/git
~~~~

The wrapper saves its index copy back when a read command refreshed it.

~~~~sh
rm -rf /tmp/coverage-demo/git-probe && cp -R /tmp/coverage-demo/copy /tmp/coverage-demo/git-probe && sleep 2 && stat -c 'before  %y' /tmp/coverage-demo/git-probe/.git/index && git --no-optional-locks -C /tmp/coverage-demo/git-probe status --short --branch --ignored && stat -c 'after --no-optional-locks status via wrapper  %y' /tmp/coverage-demo/git-probe/.git/index && git --no-optional-locks -C /tmp/coverage-demo/git-probe log --oneline -n 1 && git --no-optional-locks -C /tmp/coverage-demo/git-probe ls-files >/dev/null && stat -c 'after log and ls-files via wrapper  %y' /tmp/coverage-demo/git-probe/.git/index; rm -rf /tmp/coverage-demo/git-probe2 && cp -R /tmp/coverage-demo/copy /tmp/coverage-demo/git-probe2 && sleep 2 && stat -c 'probe2 before  %y' /tmp/coverage-demo/git-probe2/.git/index && /usr/bin/git --no-optional-locks -C /tmp/coverage-demo/git-probe2 status --short --branch --ignored && stat -c 'probe2 after --no-optional-locks status with /usr/bin/git  %y' /tmp/coverage-demo/git-probe2/.git/index
~~~~

On a fresh copy, the git commands I ran in the checkout (`status`, `log`, `ls-files`, all with `--no-optional-locks`) leave the index untouched.

~~~~sh
rm -rf /tmp/coverage-demo/git-probe3 && cp -R /tmp/coverage-demo/copy /tmp/coverage-demo/git-probe3 && sleep 2 && stat -c 'probe3 before  %y' /tmp/coverage-demo/git-probe3/.git/index /tmp/coverage-demo/git-probe3/.git && git -C /tmp/coverage-demo/git-probe3 status --short --branch && stat -c 'probe3 after a plain status via wrapper  %y' /tmp/coverage-demo/git-probe3/.git/index /tmp/coverage-demo/git-probe3/.git; cmp /tmp/coverage-demo/copy/.git/index /tmp/coverage-demo/git-probe3/.git/index; echo "cmp-exit=$?"; git --no-optional-locks -C /tmp/coverage-demo/git-probe3 ls-files -s | sha256sum; git --no-optional-locks -C /home/claude/codepail ls-files -s | sha256sum; git --no-optional-locks -C /home/claude/codepail ls-tree -r HEAD | awk '{print $1, $3 " 0\t" $4}' | sha256sum; git --no-optional-locks -C /home/claude/codepail ls-files -s | head -2; git --no-optional-locks -C /home/claude/codepail ls-tree -r HEAD | head -2
~~~~

A plain `git status` does rewrite the index, with the same 12 ms gap between `index` and `.git` seen in the real checkout. I ran no plain `git status` there, so I cannot say what did. The real index's entries hash the same as `HEAD`'s tree, so only cached file times can differ.

**57.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF'
import json
rows = {r["id"]: r for r in map(json.loads, open("/tmp/coverage-demo/mutation/results.jsonl"))}
for i in ("m02", "m05", "g473", "g474", "g457", "g459", "g617", "g001", "g179", "g180", "g244", "g246"):
    r = rows[i]
    print(i, f'L{r["line"]}', r["op"], r["status"], "|", r["old"][:70].replace("\n", " "), "->", r["new"][:70], "|", r["first"][:150])
gen = [r for r in rows.values() if r["op"] != "manual"]
man = [r for r in rows.values() if r["op"] == "manual"]
print("generated:", len(gen), "killed", sum(r["status"] == "killed" for r in gen), "survived", sum(r["status"] == "survived" for r in gen))
print("hand-written:", len(man), "killed", sum(r["status"] == "killed" for r in man), "survived", sum(r["status"] == "survived" for r in man))
EOF
~~~~

Generated: 637, of which 575 caught and 62 passed. Hand-written: 9, of which 2 caught (`m02`, `m05`) and 7 passed. Leaving `antigravity` out of `--agent all` (`m02`) is caught by `test_undetected_agents_are_skipped_unless_requested`.

**58.**

~~~~sh
grep -rn -o -E '.{0,90}install\.py.{0,90}' /tmp/coverage-demo/copy/skills /tmp/coverage-demo/copy/tests/*.md | sed -e 's#/tmp/coverage-demo/copy/##' | cut -c1-260
~~~~

Dead end: `grep` here is ugrep, which rejected the pattern as too complex.

**59.**

~~~~sh
/usr/bin/grep -rn 'install\.py' /tmp/coverage-demo/copy/skills /tmp/coverage-demo/copy/tests/*.md | sed -e 's#/tmp/coverage-demo/copy/##' | awk '{ i = index($0, "install.py"); s = i > 110 ? i - 110 : 1; print substr($0, 1, index($0, ":") ) " …" substr($0, s, 230) }' | cut -c1-300
~~~~

Callers: the skills tell people to run `python3 install.py <skill>` from a matching checkout, a form the tests already cover for every skill name. This printed one line from each matching `SKILL.md` in the copy.

**60.**

~~~~sh
sed -n '88,93p;183,187p;226,236p;262,268p;316,321p;327,335p;341,351p;395,404p' /tmp/coverage-demo/copy/install.py; echo ---; sed -n '496,502p;667,671p;711,714p' /tmp/coverage-demo/copy/tests/test_install.py; echo ---; /usr/bin/grep -n 'works from any directory\|Use `--agent all`\|It also checks every folder\|If it cannot read an agent' /tmp/coverage-demo/copy/README.md | cut -c1-60; /usr/bin/grep -n 'unittest discover' /tmp/coverage-demo/copy/README.md /tmp/coverage-demo/copy/.github/workflows/ci.yml | cut -c1-120
~~~~

Re-read the quoted lines to confirm numbers and wording.

**61.** Write tool: `/home/claude/work/demo-runs/coverage-install/report.md`, first draft.

**62.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF'
from pathlib import Path
path = Path("/home/claude/work/demo-runs/coverage-install/report.md")
text = path.read_text()
edits = [
    ("they catch most small regressions. Nine regressions still pass all 82 tests. The three that matter most:",
     "they catch most small regressions. Nine regressions still pass all 82 tests, and three more changes pass where I found no stated requirement. The three that matter most:"),
    ("Each finding was confirmed two ways.", "Each of the nine was confirmed two ways."),
    ("  - 2 in `test_prune.py` need a newer Git. They do not touch the installer.",
     "  - 2 in `test_prune.py` skip with `Git lacks configured hooks` (Git 2.43.0 here). They do not touch the installer."),
    ("A symlink to the checkout appears only as an `--into` value (`:526`, `:596`).",
     "A symlink to the checkout appears only as a destination folder (`:526`, `:596`), never as the script's path."),
    ("With `~/.claude/skills` present and read-only, the unchanged installer stops with",
     "With `~/.claude/skills` present and read-only, and the installer run as an unprivileged user, the unchanged installer stops with"),
    ("The missing-`SKILL.md` test looks only for the path in the output (`:226`), which the later read at `install.py:266` also prints.",
     "Tests of a missing `SKILL.md` look only for the path in the output (`:226`, `:288`, `:312`), which the later read at `install.py:266` also prints."),
    ("A `workflow-version` line outside the header is accepted, so a skill with no version in its header installs.",
     "A `workflow-version` line outside the header is accepted, so a skill with no version in its header passes the version check."),
    ("- **Progress lines.** `Would link` and `Linked` can name the wrong source (`install.py:325`, `:353`), and only the first `(same as …)` note may print (`install.py:397`). `assertLine` checks only the start of a line (`:176-178`). Five changes pass.",
     "- **Progress lines.** `Would link` and `Linked` can name the wrong source (`install.py:325`, `:353`). I ran both. A change that prints only the first `(same as …)` note (`install.py:397`) also passes. I read that one but did not run it by hand. `assertLine` checks only the start of a line (`:176-178`). Five changes to these lines pass."),
    ("- **Message wording.** Ten pieces of error text can change unnoticed.",
     "- **Message wording.** Ten pieces of message text can change unnoticed. I did not run these by hand."),
    ("- **Running the suite as root.** Four of the 577 caught changes are caught only by the two tests that skip for root, so they pass when the suite runs as root. They are at",
     "- **Running the suite as root.** Four of the 577 caught changes are caught only by the two tests that skip for root, so they pass when the suite runs as root. I checked those four and did not rerun all 577 as root. They are at"),
    ("| Locale | `g130` |\n",
     "| Locale | `g130` |\n| Message wording | `g116`, `g250`, `g255`, `g320`, `g385`, `g478`, `g498`, `g500`, `g525`, `g604` |\n"),
]
for old, new in edits:
    assert text.count(old) == 1, old
    text = text.replace(old, new)
path.write_text(text)
print("edits applied:", len(edits))
EOF
wc -l /home/claude/work/demo-runs/coverage-install/report.md
~~~~

Corrected eleven statements in the draft so each matches what was checked.

**63.** Read tool: `/home/claude/work/demo-runs/coverage-install/report.md` (proofread).

**64.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF'
from pathlib import Path
path = Path("/home/claude/work/demo-runs/coverage-install/report.md")
text = path.read_text()
edits = [
    ("and three more changes pass where I found no stated requirement.",
     "and three more kinds of change pass where I found no stated requirement."),
    ("- **Where I looked:** `install.py`, the README's Install and Development sections, `.github/workflows/ci.yml`, and `tests/test_install.py`, the only test file that imports or runs the installer.",
     "- **Where I looked:** `install.py`, the README's Install and Development sections, `pyproject.toml`, `.github/workflows/ci.yml`, and `tests/test_install.py`, the only test file that imports or runs the installer."),
    ("82 tests, no failures. As an unprivileged user 4 are skipped, as root 6:",
     "82 tests, no failures, on Linux with Python 3.13.18. As an unprivileged user 4 are skipped, as root 6:"),
    ("That counts the test process and 156 installer subprocesses. Measured as root on Linux with Python 3.13.18.",
     "That counts the test process and 156 installer subprocesses. Measured as root."),
    ("With `~/.claude/skills` linked to `~/shared`, `--into ~/shared/sub` links into both.",
     "With `~/.claude/skills` a symlink to `~/shared`, `--into ~/shared/sub` links into both."),
    ("I could not mount a case-insensitive filesystem here (two attempts, and the kernel lacks support).",
     "I could not mount a case-insensitive filesystem here: a casefold tmpfs mount failed, and the kernel is built without `CONFIG_UNICODE`."),
]
for old, new in edits:
    assert text.count(old) == 1, old
    text = text.replace(old, new)
path.write_text(text)
print("edits applied:", len(edits))
EOF
/usr/bin/grep -c '' /home/claude/work/demo-runs/coverage-install/report.md
~~~~

Six more corrections, among them replacing "two attempts" with what actually happened in entries 29 and 30.

**65.**

~~~~sh
date; git --no-optional-locks -C /home/claude/codepail status --short --branch --ignored; git -C /home/claude/codepail rev-parse HEAD; find /home/claude/codepail -newermt '2026-12-20 08:35:00'; stat -c '%y %n' /home/claude/codepail/.git/index; diff -r --exclude=__pycache__ /home/claude/codepail /tmp/coverage-demo/copy; echo "diff-exit=$?"; ls -d /root/.agents /root/.gemini 2>&1; ls -A /tmp/coverage-demo/home /tmp/coverage-demo/fake-root; ps aux | /usr/bin/grep -c '[u]nittest discover'; du -sh /tmp/coverage-demo; ls -la /home/claude/work/demo-runs/coverage-install/
~~~~

Final state at 09:31: checkout clean at the same commit and identical to the copy, index time still 08:36:03, no installer folders in the real home, no test process left running, 172 MB under `/tmp/coverage-demo`.

**66.**

~~~~sh
stat -c '%y %n' /root/.claude /root/.claude/skills; ls -la --time-style=full-iso /root/.claude/skills | head -20; find /root -maxdepth 3 -lname '*codepail*' 2>/dev/null | head; find /root -maxdepth 4 -lname '*coverage-demo*' 2>/dev/null | head; echo "find-done"
~~~~

`/root/.claude/skills` was last changed at 08:24, before this run. It holds two folders that are not from this project, and no link under `/root` points at the checkout or the copy.

**67.** Write tool: this file, without the appendix.

**68.**

~~~~sh
ls -la /home/claude/work/demo-runs/coverage-install/; ls -d /root/.claude/projects/*/ 2>&1 | head -20; find /root/.claude/projects -maxdepth 3 -name '*.jsonl' -newermt '2026-12-20 08:00:00' -printf '%TT %s %p\n' 2>/dev/null | sort | tail -20
~~~~

Looked for a saved transcript of this session, to compare the commands in this log with it. One project folder, and no transcript at that depth.

**69.**

~~~~sh
find /root/.claude/projects -newermt '2026-12-20 08:00:00' -type f -printf '%TT %s %p\n' 2>/dev/null | sort | tail -20; echo "---"; find /root/.claude/projects -maxdepth 4 | head -30
~~~~

Dead end: no transcript of this run is kept there. The folder holds only two tool-output files from 08:24, before this run, which I did not open.

**70.**

~~~~sh
cd /tmp/coverage-demo && for f in baseline.log baseline-user.log cov-root.log; do echo "== $f"; /usr/bin/grep -E '^(Ran |OK|FAILED|real)' $f; /usr/bin/grep -c -E '\.\.\. ok$' $f; /usr/bin/grep -E '\.\.\. skipped' $f | sed -E 's/ \(.*\) \.\.\. / ... /' | cut -c1-150; done; echo "== campaign"; tail -n 2 mutation-run.log | cut -c1-200; tail -n 2 mutation-rerun.log | cut -c1-200; /usr/bin/grep -c '' mutation/results.jsonl mutation-rerun/results.jsonl mutation-list.txt confirm.log confirm-root-only.log; tail -n 1 mutation-list.txt | cut -c1-120; echo "== confirm"; awk '{print $2, $3, $4, $5, $6, $7}' confirm.log | sort | uniq -c; cut -c1-200 confirm-root-only.log; echo "== coverage"; ls -A covdata-root-raw | /usr/bin/grep -c ''; /tmp/coverage-demo/venv/bin/python -m coverage report --rcfile=/tmp/coverage-demo/coveragerc 2>&1 | tail -n 4; echo "== times"; stat -c '%w  born  %n' /tmp/coverage-demo/copy /tmp/coverage-demo/bin/sandbox.sh /tmp/coverage-demo/baseline.log /tmp/coverage-demo/venv; stat -c '%y  changed  %n' /home/claude/codepail/.git/index /tmp/coverage-demo/copy/.git/index
~~~~

The saved logs agree with the numbers above and in the report: 82 tests with 6 and 4 skipped, 646 and 577 variants in 696 and 282 seconds, 69 and 69 whole-suite passes, 229 statements and 100 branches, and the copy made at 08:39:13, after the index rewrite.

**71.**

~~~~sh
cd /tmp/coverage-demo && /usr/bin/grep -E '^(FAIL|ERROR): ' confirm/g474/user.log confirm/g457/user.log confirm/g459/user.log confirm/g617/user.log | cut -c1-220; echo "== fence and newline check"; for f in bin/sandbox.sh bin/sandbox-user.sh coveragerc bin/mutate.py manual.json bin/confirm.py bin/demo.sh; do printf '%s  lines=%s  tilde-fences=%s  last-byte=%s\n' "$f" "$(/usr/bin/grep -c '' "$f")" "$(/usr/bin/grep -c '^~~~' "$f")" "$(tail -c 1 "$f" | od -An -c | tr -d ' ')"; done; echo "== log file so far"; /usr/bin/grep -c '' /home/claude/work/demo-runs/coverage-install/actions.md; tail -n 3 /home/claude/work/demo-runs/coverage-install/actions.md; tail -c 1 /home/claude/work/demo-runs/coverage-install/actions.md | od -An -c
~~~~

The four root-only variants fail nothing except the two tests that skip for root (`g474`'s three failures are subtests of one test). The helper files hold no `~~~` line and end with a newline, so the appendix can quote them.

**72.** Read tool: `/home/claude/work/demo-runs/coverage-install/report.md` (whole file), to check it against the saved evidence.

**73.**

~~~~sh
cd /tmp/coverage-demo && python3 -B - <<'EOF'
import json
rows = {r["id"]: r for r in map(json.loads, open("/tmp/coverage-demo/mutation/results.jsonl"))}
groups = {
    "1": ["g001"], "2": ["m01"], "3": ["g461", "g464"], "4": ["g329", "g341"],
    "5": ["m09", "g534", "g535", "g538", "g539", "g542", "g543", "g544", "g547", "g555", "g557", "g558", "g563", "g564", "g566", "g570", "g572", "g576"],
    "6": ["m06"], "7": ["g245"], "8": ["m07", "m08", "g132", "g133"], "9": ["g200"],
    "progress": ["m03", "m04", "g486", "g532", "g611"], "locale": ["g130"],
    "wording": ["g116", "g250", "g255", "g320", "g385", "g478", "g498", "g500", "g525", "g604"],
    "race-only": ["g512"],
    "no effect": ["g122", "g185", "g193", "g248", "g267", "g283", "g284", "g400", "g416", "g429", "g434", "g455", "g468", "g507", "g508", "g510", "g513", "g518", "g519", "g520", "g586"],
    "root-only (caught as user)": ["g457", "g459", "g474", "g617"],
}
listed = [i for name, ids in groups.items() if not name.startswith("root-only") for i in ids]
survived = sorted(i for i, r in rows.items() if r["status"] == "survived")
print("survivors:", len(survived), "listed:", len(listed), "same set:", sorted(listed) == survived, "duplicates:", len(listed) - len(set(listed)))
for name, ids in groups.items():
    print(f"[{name}]", len(ids))
    for i in ids:
        r = rows[i]
        old = r["old"].replace("\n", " ")[:62]
        new = r["new"].replace("\n", " ")[:62]
        print(f'   {i} L{r["line"]} {r["status"]:8} {r["op"]:14} {old!r} -> {new!r}')
EOF
/usr/bin/grep -n -E 'Use one complete release|Rerun after fixing this|Nothing changed|"absent"|def workflow_version|def detect_agents|def checked_destinations|def checked_sources|def install\(|def main\(' /tmp/coverage-demo/copy/install.py | cut -c1-150
~~~~

Each of the 69 passing variants is filed in exactly one group, and each sits on the line the report cites.

**74.**

~~~~sh
cd /tmp/coverage-demo && sed -n '341,347p' copy/install.py; echo "--- g512"; tail -n +3 mutation/diffs/g512.diff; echo "--- demo.sh"; cat bin/demo.sh
~~~~

`g512` drops the `isdir` test on line 345. The demo script replaces the temporary home with `~` in what it prints.

**75.**

~~~~sh
cd /tmp/coverage-demo && /usr/bin/grep -n -E '"~"|expanduser|~/' copy/install.py | cut -c1-160; echo "--- rerun of every demo scenario"; for s in symlinked-path readonly-folder agent-all nested-via-link skill-md-link dot-dot-into version-in-body unreadable-only locale help preview; do /tmp/coverage-demo/bin/sandbox-user.sh /tmp/coverage-demo bash bin/demo.sh $s 2>&1 | sed -e 's#/tmp/coverage-demo/demo/checkouts/#<checkouts>/#g'; done > /tmp/coverage-demo/demo/rerun.log 2>&1; echo "exit=$?"; /usr/bin/grep -c '' /tmp/coverage-demo/demo/rerun.log; sed -n '1,75p' /tmp/coverage-demo/demo/rerun.log | cut -c1-250
~~~~

The installer itself prints full paths, so the `~` in quoted output is the demo script's shortening. Reran all eleven demos and saved the output (295 lines). The first part matches the report's quotations for findings 1 to 3.

**76.**

~~~~sh
sed -n '75,200p' /tmp/coverage-demo/demo/rerun.log | cut -c1-260
~~~~

~~~~sh
sed -n '200,295p' /tmp/coverage-demo/demo/rerun.log | cut -c1-260
~~~~

The rest of the saved output matches the report's quotations for findings 4 to 9, the locale case and the progress lines.

**77.**

~~~~sh
cd /tmp/coverage-demo/copy && sed -n '52,84p' tests/test_install.py; echo "--- helpers"; /usr/bin/grep -n -E '^    def (refused|assertLinked|assertLine|cli|run_cli|install)\b|self\.(claude_dest|antigravity_dest|dest|claude|checkout) = ' tests/test_install.py; echo "--- 176-200"; sed -n '176,200p' tests/test_install.py; echo "--- 492-502"; sed -n '492,502p' tests/test_install.py; echo "--- 524-528, 594-598"; sed -n '524,528p;594,598p' tests/test_install.py
~~~~

Confirmed the helper names the report's assertions use (`cli(..., repo=)`, `refused`, `assertLinked`, `claude_dest`, `antigravity_dest`) and the lines cited for findings 1 and 2.

**78.**

~~~~sh
cd /tmp/coverage-demo/copy && sed -n '84,104p' tests/test_install.py; echo "--- 664-737"; sed -n '664,737p' tests/test_install.py; echo "--- install.py 142-176"; sed -n '142,176p' install.py
~~~~

Confirmed what `refused` asserts, and that neither permission test creates `~/.claude/skills` or denies read access alone.

**79.**

~~~~sh
cd /tmp/coverage-demo && sed -n '86,104p' copy/install.py; for v in m07 m08 g132 g133; do echo "##### $v"; tail -n +3 mutation/diffs/$v.diff; done; echo "--- manual.json entries"; python3 -B -c "
import json
for item in json.load(open('/tmp/coverage-demo/manual.json')):
    print(item.get('id'), '|', item.get('note'))
"; echo "--- tests 229-236"; sed -n '226,236p' copy/tests/test_install.py
~~~~

Found a mistake in the report as it stood: `g133` (`split(…, 2)[0]`) changes nothing and did not belong under finding 8, and `m08` accepts extra text on the header line, which is a different case from a line outside the header.

**80.**

~~~~sh
cd /tmp/coverage-demo && for v in g122 g185 g193 g248 g267 g283 g284 g400 g416 g429 g434 g455 g468 g507 g508 g510 g512 g513 g518 g519 g520 g586 g133 g464 g341; do echo "##### $v"; tail -n +3 mutation/diffs/$v.diff | /usr/bin/grep -E '^(@@|[-+])' | cut -c1-200; done
~~~~

Printed the other variants that were judged by reading, to judge each one again.

**81.** Read tool: `/tmp/coverage-demo/copy/install.py`, lines 56 to 141 and 170 to 413.
Re-read the code around each of those variants. The earlier judgement held for all of them except `g133`, which moved to the no-visible-effect group (now 22).

**82.**

~~~~sh
cd /tmp/coverage-demo/copy && sed -n '578,662p' tests/test_install.py; echo "--- platform notes in README"; /usr/bin/grep -n -i -E 'windows|macos|linux|WSL' README.md | cut -c1-200
~~~~

The README names macOS and Linux only (line 41), so the two `target_is_directory` variants change nothing on a supported system.

**83.** Write tool: `/tmp/coverage-demo/proposed/audit_checks.py` (appendix).
The assertions the report names, written as 12 throwaway tests outside the checkout.

**84.**

~~~~sh
cd /tmp/coverage-demo && for v in orig g001 m01 g461 g464 g329 g341 m09 m06 g245 m07 g132 m08 g200; do d=proposed/checkouts/$v; mkdir -p $d/tests && cp -R copy/skills $d/ && cp copy/tests/test_install.py $d/tests/ && if [ $v = orig ]; then cp copy/install.py $d/; else cp mutation/src/$v.py $d/install.py; fi; done; ls proposed/checkouts | tr '\n' ' '; echo; for v in g001 m01 g461 g464 g329 g341 m09 m06 g245 m07 g132 m08 g200; do printf '%s changed-lines=%s\n' $v "$(diff proposed/checkouts/orig/install.py proposed/checkouts/$v/install.py | /usr/bin/grep -c '^>')"; done; cmp copy/install.py proposed/checkouts/orig/install.py && echo "orig is the unchanged installer"; diff -r copy/skills proposed/checkouts/orig/skills && echo "skills identical"
~~~~

Built one small checkout per variant. Each differs from the unchanged installer by one line.

**85.**

~~~~sh
cd /tmp/coverage-demo && mkdir -p proposed/logs && check() { who=$1; v=$2; pattern=$3; d=/tmp/coverage-demo/proposed/checkouts/$v; log=/tmp/coverage-demo/proposed/logs/$who-$v-$pattern.log; if [ $who = root ]; then box=bin/sandbox.sh; else box=bin/sandbox-user.sh; fi; $box $d env PYTHONPATH=$d/tests:/tmp/coverage-demo/proposed python3 -m unittest -v -k $pattern audit_checks > $log 2>&1 < /dev/null; printf '%-4s %-5s %-40s exit=%s  %s | %s\n' $who $v $pattern $? "$(/usr/bin/grep -E '^Ran ' $log | cut -d' ' -f1-3)" "$(tail -n 1 $log)"; }; check user orig test_gap; check root orig test_gap; while read v pattern; do check user $v $pattern; done <<'EOF'
g001 test_gap1_
m01 test_gap2_
g461 test_gap3_
g464 test_gap3_
g329 test_gap4_
g341 test_gap4_
m09 test_gap5_
m06 test_gap6_
g245 test_gap7_
m07 test_gap8_version_line_only
g132 test_gap8_version_line_only
m08 test_gap8_version_line_commented
g200 test_gap9_
EOF
check root g461 test_gap3_existing_skills_folder_denied; check root g464 test_gap3_existing_skills_folder_denied; check root g200 test_gap9_read_access_denied; echo "--- per-test lines, unchanged installer as user"; /usr/bin/grep -E ' \.\.\. ' proposed/logs/user-orig-test_gap.log | sed -E 's/ \(audit_checks[^)]*\)//' | cut -c1-140; echo "--- skipped as root"; /usr/bin/grep -E 'skipped' proposed/logs/root-orig-test_gap.log | sed -E 's/ \(audit_checks[^)]*\)//' | cut -c1-140; echo "--- failures and errors with each variant"; cd proposed/logs && /usr/bin/grep -E '^(FAIL|ERROR): ' *.log | sed -E 's/ \(audit_checks[^)]*\)//' | cut -c1-170; ls -A /tmp/coverage-demo/home /tmp/coverage-demo/fake-root
~~~~

All 12 assertions pass with the unchanged installer. As root, 2 of them skip. Each fails with the variant it is meant to catch, and the two `os.access` forms also fail with their variants as root.

**86.**

~~~~sh
cd /tmp/coverage-demo/proposed/logs && for f in user-g001-test_gap1_.log user-m01-test_gap2_.log user-g461-test_gap3_.log user-g329-test_gap4_.log user-m09-test_gap5_.log user-m06-test_gap6_.log user-g245-test_gap7_.log user-m07-test_gap8_version_line_only.log user-m08-test_gap8_version_line_commented.log user-g200-test_gap9_.log root-g461-test_gap3_existing_skills_folder_denied.log; do echo "== $f"; /usr/bin/grep -E '^(AssertionError|FileNotFoundError|[A-Za-z]+Error)' $f | sed -E 's#/tmp/coverage-demo/tmp/tmp[A-Za-z0-9_]+#~#g; s#/tmp/coverage-demo/proposed/checkouts/#<checkouts>/#g' | cut -c1-230; done
~~~~

The failures are the expected ones: a refusal where links were expected, a folder that was never created, a refusal that did not come, or the `--help` traceback.

**87.**

~~~~sh
cd /tmp/coverage-demo && /tmp/coverage-demo/venv/bin/python - <<'EOF'
import collections, glob, re
from coverage import CoverageData
kinds = collections.Counter()
empty = 0
for name in glob.glob("/tmp/coverage-demo/covdata-root-raw/.coverage.*"):
    data = CoverageData(basename=name)
    data.read()
    files = data.measured_files()
    empty += not files
    for measured in files:
        kinds[re.sub(r"/tmp[A-Za-z0-9_]+/", "/<temp home>/", measured)] += 1
for path, count in sorted(kinds.items()):
    print(count, path)
print("data files:", len(glob.glob("/tmp/coverage-demo/covdata-root-raw/.coverage.*")), "with nothing measured:", empty)
EOF
~~~~

Same counts as entry 37: 1 data file from the test process and 156 from installer subprocesses measured `install.py`, and 9 measured nothing.

**88.**

~~~~sh
cd /tmp/coverage-demo && for v in g534 g535 g538 g539 g542 g543 g544 g547 g555 g557 g558 g563 g564 g566 g570 g572 g576; do d=/tmp/coverage-demo/proposed/checkouts/$v; mkdir -p $d/tests && cp -R copy/skills $d/ && cp copy/tests/test_install.py $d/tests/ && cp mutation/src/$v.py $d/install.py; log=/tmp/coverage-demo/proposed/logs/user-$v-test_gap5_.log; bin/sandbox-user.sh $d env PYTHONPATH=$d/tests:/tmp/coverage-demo/proposed python3 -m unittest -v -k test_gap5_ audit_checks > $log 2>&1 < /dev/null; printf '%s exit=%s %s | %s\n' $v $? "$(/usr/bin/grep -E '^Ran ' $log | cut -d' ' -f1-3)" "$(tail -n 1 $log)"; done
~~~~

The `--help` assertion passes with all 17 help-wording variants, so it catches the traceback and nothing else.

**89.** Edit tool: `/home/claude/work/demo-runs/coverage-install/report.md`, eleven corrections from the re-check:
- "no tests were added to it", and a third confirmation step (the named assertions were run).
- Finding 1: the command run from inside the linked folder is quoted as run (`--dry-run triage`), "runs it by a path that crosses a symlink", and the assertion is spelled with `cli(..., repo=alias)`.
- Finding 3: the assertion is given in the two forms that were run.
- Row 5: the `--help` assertion catches the traceback only.
- Row 8: `m08` is described as its own case and `g133` is removed.
- No visible effect: 21 became 22, limited to Linux and macOS, and marked as not run by hand.
- Evidence: `demo/rerun.log`, the note on `~`, and `proposed/` were added. The table's rows for findings 5 and 8 were reworded, and three rows were added so that all 69 passing variants and the four root-only ones are listed.

**90.**

~~~~sh
ls -la --time-style=full-iso /home/claude/work/demo-runs/ | awk '{print $6, $7, $9}'; echo "--- newest entries under the checkout's .git"; ls -lat --time-style=full-iso /home/claude/codepail/.git | head -6 | awk '{print $6, $7, $9}'; echo "--- anything in the checkout newer than the index rewrite"; find /home/claude/codepail -newermt '2026-12-20 08:36:04' | head
~~~~

Two other runs have output folders beside this one (`ci-pr-21` and `panel-install`). Nothing in the checkout is newer than the index rewrite at 08:36:03.

**91.** Edit tool: `report.md`, one sentence added to Evidence about the index rewrite. Read tool: `report.md` (whole file).

**92.**

~~~~sh
cd /tmp/coverage-demo/copy && /usr/bin/grep -n -E 'def run_with_streams|def run_main|def cli|install\.py"|repo=|symlink_to\(self\.repo|"checkout link"|sys\.argv|"argv"' tests/test_install.py | cut -c1-170
~~~~

The tests start the installer as a subprocess at lines 77, 140 and 876, always by a path under the resolved temporary home.

**93.**

~~~~sh
cd /tmp/coverage-demo/copy && sed -n '216,228p;284,350p' tests/test_install.py; echo "--- 529-556"; sed -n '529,556p' tests/test_install.py; echo "--- 750-762"; sed -n '750,762p' tests/test_install.py; echo "--- 870-880"; sed -n '870,880p' tests/test_install.py
~~~~

Confirmed the test lines cited in the table. In the `..` test, the link before the `..` does not exist yet when the path is read.

**94.** Edit tool: `report.md`, three corrections: the nearest test for finding 1 now cites the three places the installer is started, row 7 gives the reason found in entry 93, and row 8 says "the only test of a missing line".

**95.**

~~~~sh
cd /tmp/coverage-demo/copy && sed -n '557,577p' tests/test_install.py
~~~~

Dead end: these lines hold a different test, not the letter-case one I was looking for.

**96.**

~~~~sh
cd /tmp/coverage-demo/copy && /usr/bin/grep -n -E 'def test_equivalent_spelling_on_case_insensitive_filesystem|def test_letter_case_cannot_reach|Case-sensitive filesystem' tests/test_install.py; n=$(/usr/bin/grep -n 'def test_equivalent_spelling_on_case_insensitive_filesystem' tests/test_install.py | cut -d: -f1); sed -n "${n},$((n+24))p" tests/test_install.py
~~~~

The two skipped letter-case tests (lines 446 and 609) cover an existing link under another spelling and a nested `--into`. Neither covers findings 1 to 9.

**97.** Read tool: `report.md`, lines 26 to 65. Edit tool: `report.md`, one wording fix (the throwaway tests ran outside the checkout).

**98.** Edit tool: this file. Corrected three entry numbers in the notes at the top, added to those notes, and replaced the end of the log, which had listed the appendix and final check before they ran, with entries 68 onward.

**99.**

~~~~sh
cd /tmp/coverage-demo && for f in bin/sandbox.sh bin/sandbox-user.sh coveragerc bin/mutate.py manual.json bin/confirm.py bin/demo.sh proposed/audit_checks.py; do case $f in *.py) lang=python ;; *.sh) lang=sh ;; *.json) lang=json ;; *) lang=ini ;; esac; printf '\n### `/tmp/coverage-demo/%s`\n\n~~~~%s\n' "$f" "$lang"; cat "$f"; printf '~~~~\n'; done >> /home/claude/work/demo-runs/coverage-install/actions.md
~~~~

Appended the eight helper files below as the appendix. It printed nothing.

**100.**

~~~~sh
date; ls -la /home/claude/work/demo-runs/coverage-install/; wc -l /home/claude/work/demo-runs/coverage-install/report.md /home/claude/work/demo-runs/coverage-install/actions.md; /usr/bin/grep -c '^### `/tmp/coverage-demo/' /home/claude/work/demo-runs/coverage-install/actions.md; git --no-optional-locks -C /home/claude/codepail status --short --branch --ignored; git -C /home/claude/codepail rev-parse HEAD; stat -c '%y %n' /home/claude/codepail/.git/index; find /home/claude/codepail -newermt '2026-12-20 08:36:04' | head; diff -r --exclude=__pycache__ /home/claude/codepail /tmp/coverage-demo/copy; echo "diff-exit=$?"; sha256sum /home/claude/codepail/install.py; ls -d /root/.agents /root/.gemini 2>&1; ls -A /root/.claude/skills; ls -A /tmp/coverage-demo/home /tmp/coverage-demo/fake-root; ps aux | /usr/bin/grep -c '[u]nittest'; du -sh /tmp/coverage-demo
~~~~

Final state at 09:55. The report has 107 lines and this log has eight appendix sections. The checkout is clean at the same commit, identical to the copy, with `install.py` unchanged (sha256 `1f1485…2ce7`) and the index time still 08:36:03. The real home has no `.agents` or `.gemini`, and `/root/.claude/skills` holds only the two folders it had before. The sandbox home folders are empty, no test process is running, and `/tmp/coverage-demo` holds 189 MB.

**101.** Edit tool: this file, to replace the placeholder notes of entries 99 and 100 with what those two commands showed. Read tool: this file, in three parts, to proofread the log and the end of the appendix.

**102.** Memory tools (read-only): listed the project memory folder and read its index and its note on Python tooling.
They agree with the repository (the CI matrix, the PyYAML test group, merge commit `73644a0`). Nothing in the report comes from them.

**103.** Edit tool: this file, to extend entry 101 and add entries 102 and 103.

## Appendix: helper files

These are the files as they stood at the end of the run.

### `/tmp/coverage-demo/bin/sandbox.sh`

~~~~sh
#!/bin/sh
# Run a command for the coverage audit without any way to reach the real home
# folder or to change the real checkout.
#
# Inside a private mount namespace:
#   - /root (the home folder in the passwd entry) is hidden behind an empty folder,
#   - /home/claude (which holds the real checkout) is read-only,
#   - the environment is replaced: HOME and TMPDIR point under /tmp/coverage-demo.
# If any mount fails, the command is not run.
#
# Usage: sandbox.sh <working directory> <command> [args...]
set -eu
exec unshare -m /bin/sh -c '
  set -eu
  mount --bind /tmp/coverage-demo/fake-root /root
  mount --bind /home/claude /home/claude
  mount -o remount,bind,ro /home/claude
  cd "$1"
  shift
  exec env -i PATH=/usr/local/bin:/usr/bin:/bin HOME=/tmp/coverage-demo/home \
    TMPDIR=/tmp/coverage-demo/tmp PYTHONDONTWRITEBYTECODE=1 "$@"
' sandbox "$@"
~~~~

### `/tmp/coverage-demo/bin/sandbox-user.sh`

~~~~sh
#!/bin/sh
# Same isolation as sandbox.sh, but the command runs as the unprivileged user
# "nobody" (uid 65534) instead of root, the way CI runs the tests. That lets the
# two tests marked "Permissions do not apply to root" run.
#
# Inside a private mount namespace:
#   - /root (the home folder in root's passwd entry) is hidden behind an empty folder,
#   - /home/claude (which holds the real checkout) is read-only,
#   - the environment is replaced: HOME and TMPDIR point under /tmp/coverage-demo.
# If any mount fails, the command is not run.
#
# Usage: sandbox-user.sh <working directory> <command> [args...]
set -eu
exec unshare -m /bin/sh -c '
  set -eu
  mount --bind /tmp/coverage-demo/fake-root /root
  mount --bind /home/claude /home/claude
  mount -o remount,bind,ro /home/claude
  cd "$1"
  shift
  exec setpriv --reuid=65534 --regid=65534 --clear-groups \
    env -i PATH=/usr/local/bin:/usr/bin:/bin HOME=/tmp/coverage-demo/home \
    TMPDIR=/tmp/coverage-demo/tmp PYTHONDONTWRITEBYTECODE=1 "$@"
' sandbox "$@"
~~~~

### `/tmp/coverage-demo/coveragerc`

~~~~ini
# Coverage settings for the audit of install.py. Kept outside the checkout.
# The tests run the installer two ways: imported in the test process, and as a
# subprocess from copies under each test's temporary home. Both are measured,
# and the copies are mapped back onto the one install.py when data is combined.
[run]
branch = True
parallel = True
data_file = /tmp/coverage-demo/covdata/.coverage
include =
    */install.py

[paths]
installer =
    /tmp/coverage-demo/copy/
    /tmp/coverage-demo/tmp/*/checkout with spaces/
    /tmp/coverage-demo/tmp/*/.agents/skills/
    /tmp/coverage-demo/tmp/*/.agents/

[report]
show_missing = True
~~~~

### `/tmp/coverage-demo/bin/mutate.py`

~~~~python
#!/usr/bin/env python3
"""Mutation runs for the coverage audit of install.py.

Makes one small change at a time to a copy of install.py, runs the installer tests against it
inside the sandbox as an unprivileged user, and records whether any test failed. A change that
no test notices marks behaviour the suite does not protect (or a change with no effect, which
has to be told apart by hand).

Nothing here touches the real checkout. The source is read from the disposable copy and each
variant is written into a worker copy under /tmp/coverage-demo/workers.

Usage:
  mutate.py list                       Print the generated variants.
  mutate.py run [--manual FILE] [ID..] Run all generated variants, or only the named ones,
                                       plus hand-written ones from FILE (JSON list of
                                       {"id", "old", "new", "note"} exact-text replacements).
"""

import ast
import copy
import difflib
import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

BASE = Path("/tmp/coverage-demo")
PRISTINE = BASE / "copy"
OUT = Path(os.environ.get("MUTATE_OUT", BASE / "mutation"))
WORKERS = Path(os.environ.get("MUTATE_WORKERS", BASE / "workers"))
SANDBOX = BASE / "bin" / "sandbox-user.sh"
SOURCE = (PRISTINE / "install.py").read_text()
TREE = ast.parse(SOURCE)
STARTS = [0]
for _line in SOURCE.splitlines(keepends=True):
    STARTS.append(STARTS[-1] + len(_line))

for _node in ast.walk(TREE):
    for _child in ast.iter_child_nodes(_node):
        _child.parent = _node
TREE.parent = None


def span(node):
    return STARTS[node.lineno - 1] + node.col_offset, STARTS[node.end_lineno - 1] + node.end_col_offset


def seg(node):
    start, end = span(node)
    return SOURCE[start:end]


def ancestors(node):
    while getattr(node, "parent", None) is not None:
        node = node.parent
        yield node


def in_function(node):
    return any(isinstance(a, (ast.FunctionDef, ast.Lambda)) for a in ancestors(node))


def is_docstring(node):
    parent = node.parent
    if not (isinstance(parent, ast.Expr) and isinstance(node, ast.Constant) and isinstance(node.value, str)):
        return False
    owner = parent.parent
    return isinstance(owner, (ast.Module, ast.FunctionDef, ast.ClassDef)) and owner.body[0] is parent


COMPARE = {
    ast.Eq: "!=",
    ast.NotEq: "==",
    ast.In: "not in",
    ast.NotIn: "in",
    ast.Is: "is not",
    ast.IsNot: "is",
    ast.Lt: ">=",
    ast.LtE: ">",
    ast.Gt: "<=",
    ast.GtE: "<",
}
SWAPS = {
    "os.path.realpath": ["os.path.abspath"],
    "os.path.abspath": ["os.path.realpath"],
    "os.path.lexists": ["os.path.exists"],
    "os.path.exists": ["os.path.lexists"],
    "os.path.isdir": ["os.path.exists"],
    "os.path.islink": ["os.path.lexists"],
    "os.path.samefile": ["(lambda a, b: os.path.realpath(a) == os.path.realpath(b))"],
    "os.stat": ["os.lstat"],
    "os.access": ["(lambda *a: True)"],
    "stat.S_ISDIR": ["stat.S_ISREG"],
    "stat.S_ISREG": ["stat.S_ISDIR"],
}
UNWRAP_FUNCTIONS = {"os.path.abspath", "os.path.realpath", "reversed", "str", "list", "dict.fromkeys"}
UNWRAP_METHODS = {"strip", "expanduser", "resolve"}


def generate():
    found = []

    def add(op, node, replacement, note=""):
        start, end = span(node)
        if SOURCE[start:end] == replacement:
            return
        found.append(
            {"op": op, "line": node.lineno, "start": start, "end": end, "new": replacement, "old": SOURCE[start:end], "note": note}
        )

    def condition(test):
        add("cond-negate", test, f"not ({seg(test)})")
        add("cond-true", test, "True")
        add("cond-false", test, "False")

    condition_tests = set()
    for node in ast.walk(TREE):
        if isinstance(node, (ast.If, ast.IfExp, ast.While)):
            condition_tests.add(node.test)
            condition(node.test)
        elif isinstance(node, ast.comprehension):
            for test in node.ifs:
                condition_tests.add(test)
                condition(test)

    for node in ast.walk(TREE):
        if isinstance(node, ast.BoolOp):
            parts = [f"({seg(value)})" for value in node.values]
            same = " and " if isinstance(node.op, ast.And) else " or "
            other = " or " if isinstance(node.op, ast.And) else " and "
            add("boolop-swap", node, other.join(parts))
            for index in range(len(parts)):
                rest = parts[:index] + parts[index + 1 :]
                add("boolop-drop", node, same.join(rest), note=f"dropped operand {index + 1}: {seg(node.values[index])}")
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and node not in condition_tests:
            new = COMPARE[type(node.ops[0])]
            add("compare-swap", node, f"({seg(node.left)}) {new} ({seg(node.comparators[0])})")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            add("bitor-drop", node, seg(node.left), note=f"dropped {seg(node.right)}")
            add("bitor-drop", node, seg(node.right), note=f"dropped {seg(node.left)}")
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and in_function(node):
            add("call-removed", node, "pass")
        elif isinstance(node, ast.Raise):
            add("raise-removed", node, "pass")
        elif isinstance(node, ast.Return) and node.value is None:
            add("return-removed", node, "pass")
        elif isinstance(node, ast.Continue):
            add("continue-removed", node, "pass")
        elif isinstance(node, (ast.Assign, ast.AugAssign)) and in_function(node):
            add("assign-removed", node, "pass")
            if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add):
                add("augassign-swap", node, f"{seg(node.target)} -= {seg(node.value)}")

        if isinstance(node, ast.Call):
            for index, keyword in enumerate(node.keywords):
                changed = copy.deepcopy(node)
                del changed.keywords[index]
                add("keyword-removed", node, ast.unparse(changed), note=f"removed {keyword.arg}={ast.unparse(keyword.value)}")
            name = ast.unparse(node.func)
            if name in UNWRAP_FUNCTIONS and len(node.args) == 1 and not node.keywords:
                add("call-unwrapped", node, f"({seg(node.args[0])})", note=f"removed {name}()")
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr in UNWRAP_METHODS
                and not node.args
                and not node.keywords
            ):
                add("call-unwrapped", node, f"({seg(node.func.value)})", note=f"removed .{node.func.attr}()")
        if isinstance(node, ast.Attribute) and ast.unparse(node) in SWAPS:
            for new in SWAPS[ast.unparse(node)]:
                add("function-swap", node, new, note=f"{ast.unparse(node)} -> {new}")
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)) and isinstance(getattr(node, "ctx", ast.Load()), ast.Load):
            for index in range(len(node.elts)):
                changed = copy.deepcopy(node)
                del changed.elts[index]
                add("element-removed", node, ast.unparse(changed), note=f"removed {ast.unparse(node.elts[index])}")
        if isinstance(node, ast.Dict):
            for index in range(len(node.keys)):
                changed = copy.deepcopy(node)
                del changed.keys[index]
                del changed.values[index]
                add("entry-removed", node, ast.unparse(changed), note=f"removed key {ast.unparse(node.keys[index])}")
        if isinstance(node, (ast.For, ast.comprehension)):
            add("loop-first-only", node.iter, f"list({seg(node.iter)})[:1]")
            add("loop-skip-first", node.iter, f"list({seg(node.iter)})[1:]")
        if isinstance(node, ast.ExceptHandler) and isinstance(node.type, (ast.Name, ast.Attribute)):
            add("handler-disabled", node.type, "ZeroDivisionError", note=f"no longer catches {seg(node.type)}")
        if isinstance(node, ast.Constant) and not is_docstring(node):
            inside_fstring = any(isinstance(a, ast.JoinedStr) for a in ancestors(node))
            if isinstance(node.value, bool):
                add("constant-bool", node, str(not node.value))
            elif isinstance(node.value, int):
                add("constant-int", node, str(node.value + 1))
            elif isinstance(node.value, str) and not inside_fstring:
                add("constant-str", node, repr("XX"))
        if isinstance(node, ast.JoinedStr) and not any(isinstance(a, ast.JoinedStr) for a in ancestors(node)):
            for index, part in enumerate(node.values):
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    changed = copy.deepcopy(node)
                    changed.values[index] = ast.Constant("XX")
                    add("fstring-text", node, ast.unparse(changed), note=f"replaced text {part.value!r}")

    unique = {}
    for item in found:
        text = SOURCE[: item["start"]] + item["new"] + SOURCE[item["end"] :]
        try:
            compile(text, "install.py", "exec")
        except SyntaxError:
            continue
        key = hashlib.sha256(text.encode()).hexdigest()
        if key not in unique:
            item["text"] = text
            unique[key] = item
    ordered = sorted(unique.values(), key=lambda item: (item["line"], item["start"], item["op"], item["new"]))
    for number, item in enumerate(ordered, start=1):
        item["id"] = f"g{number:03d}"
    return ordered


def manual(path):
    items = []
    for entry in json.loads(Path(path).read_text()):
        count = SOURCE.count(entry["old"])
        if count != 1:
            raise SystemExit(f"{entry['id']}: old text occurs {count} times, expected exactly once")
        start = SOURCE.index(entry["old"])
        text = SOURCE.replace(entry["old"], entry["new"])
        compile(text, "install.py", "exec")
        items.append(
            {
                "id": entry["id"],
                "op": "manual",
                "line": SOURCE.count("\n", 0, start) + 1,
                "old": entry["old"],
                "new": entry["new"],
                "note": entry.get("note", ""),
                "text": text,
            }
        )
    return items


def manifest(folder):
    """Describe every entry under folder except install.py and bytecode, to notice a variant that wrote into it."""
    entries = []
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder).as_posix()
        if relative == "install.py" or "__pycache__" in relative:
            continue
        if path.is_symlink():
            entries.append((relative, "link", os.readlink(path)))
        elif path.is_dir():
            entries.append((relative, "dir", ""))
        else:
            entries.append((relative, "file", hashlib.sha256(path.read_bytes()).hexdigest()))
    return entries


def fresh_worker(folder):
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(PRISTINE, folder, ignore=shutil.ignore_patterns(".git", "__pycache__"), symlinks=True)
    # The tests run as nobody. Let that user own the worker copy, as a CI user owns its checkout.
    subprocess.run(["chown", "-R", "65534:65534", str(folder)], check=True)


def run_tests(folder, timeout=300):
    command = [str(SANDBOX), str(folder), "python3", "-m", "unittest", "discover", "-s", "tests", "-p", "test_install.py", "-f"]
    started = time.time()
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "seconds": round(time.time() - started, 1), "first": "", "tail": ""}
    output = result.stdout + result.stderr
    first = ""
    for line in output.splitlines():
        if line.startswith(("FAIL: ", "ERROR: ")):
            first = line
            break
    tail = "\n".join(output.strip().splitlines()[-3:])
    status = "survived" if result.returncode == 0 and output.strip().endswith(("OK", ")")) and "\nOK" in output else "killed"
    return {"status": status, "seconds": round(time.time() - started, 1), "first": first, "tail": tail}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("list", "run"):
        raise SystemExit(__doc__)
    items = generate()
    arguments = sys.argv[2:]
    if "--manual" in arguments:
        position = arguments.index("--manual")
        items = items + manual(arguments[position + 1])
        del arguments[position : position + 2]
    if arguments:
        wanted = set(arguments)
        items = [item for item in items if item["id"] in wanted]
    if sys.argv[1] == "list":
        for item in items:
            print(f"{item['id']} L{item['line']} {item['op']}: {item['old']!r} -> {item['new']!r} {item['note']}")
        print(f"{len(items)} variants")
        return

    (OUT / "diffs").mkdir(parents=True, exist_ok=True)
    (OUT / "src").mkdir(parents=True, exist_ok=True)
    WORKERS.mkdir(exist_ok=True)
    jobs = queue.Queue()
    for item in items:
        jobs.put(item)
    lock = threading.Lock()
    results_path = OUT / "results.jsonl"

    def work(number):
        folder = WORKERS / f"w{number}"
        fresh_worker(folder)
        clean = manifest(folder)
        check = run_tests(folder)
        if check["status"] != "survived":
            print(f"Worker {number}: the unchanged copy does not pass: {check}", file=sys.stderr, flush=True)
            os._exit(2)
        while True:
            try:
                item = jobs.get_nowait()
            except queue.Empty:
                return
            (folder / "install.py").write_text(item["text"])
            outcome = run_tests(folder)
            polluted = manifest(folder) != clean
            if polluted:
                fresh_worker(folder)
            else:
                (folder / "install.py").write_text(SOURCE)
            record = {key: value for key, value in item.items() if key not in ("text", "start", "end")}
            record.update(outcome, polluted=polluted)
            diff = "".join(
                difflib.unified_diff(
                    SOURCE.splitlines(keepends=True), item["text"].splitlines(keepends=True), "a/install.py", "b/install.py", n=2
                )
            )
            (OUT / "diffs" / f"{item['id']}.diff").write_text(diff)
            (OUT / "src" / f"{item['id']}.py").write_text(item["text"])
            with lock:
                with results_path.open("a") as handle:
                    handle.write(json.dumps(record) + "\n")

    threads = [threading.Thread(target=work, args=(number,)) for number in range(4)]
    started = time.time()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(f"Ran {len(items)} variants in {round(time.time() - started)}s. Results in {results_path}")


if __name__ == "__main__":
    main()
~~~~

### `/tmp/coverage-demo/manual.json`

~~~~json
[
  {
    "id": "m01",
    "note": "--agent all no longer includes Claude Code",
    "old": "requested = list(AGENTS) if \"all\" in args.agent else args.agent",
    "new": "requested = [name for name in AGENTS if name != \"claude\"] if \"all\" in args.agent else args.agent"
  },
  {
    "id": "m02",
    "note": "--agent all no longer includes Antigravity",
    "old": "requested = list(AGENTS) if \"all\" in args.agent else args.agent",
    "new": "requested = [name for name in AGENTS if name != \"antigravity\"] if \"all\" in args.agent else args.agent"
  },
  {
    "id": "m03",
    "note": "dry-run preview names the link itself instead of the source it would point to",
    "old": "say(\"Would link\", f\"{link} -> {source}\")",
    "new": "say(\"Would link\", f\"{link} -> {link}\")"
  },
  {
    "id": "m04",
    "note": "Linked line names the link itself instead of the source",
    "old": "say(\"Linked\", f\"{link} -> {source}\")",
    "new": "say(\"Linked\", f\"{link} -> {link}\")"
  },
  {
    "id": "m05",
    "note": "folders-inside-one-another check compares the paths as typed, not where they lead",
    "old": "if other_real in real.parents:",
    "new": "if other in destination.parents:"
  },
  {
    "id": "m06",
    "note": "folders-inside-one-another check uses the other folder as typed, not where it leads",
    "old": "if other_real in real.parents:",
    "new": "if other in real.parents:"
  },
  {
    "id": "m07",
    "note": "workflow version is read from the whole SKILL.md, not only its header",
    "old": "header = file.read_text(encoding=\"utf-8\").split(\"\\n---\\n\", 1)[0]",
    "new": "header = file.read_text(encoding=\"utf-8\")"
  },
  {
    "id": "m08",
    "note": "workflow version line is matched anywhere on a line",
    "old": "r'^  workflow-version: \"([0-9]+)\"$'",
    "new": "r'workflow-version: \"([0-9]+)\"'"
  },
  {
    "id": "m09",
    "note": "a percent sign in an option's help text, which argparse cannot format",
    "old": "help=\"Also link into this skills folder, for any other agent. Repeatable.\",",
    "new": "help=\"Also link into this skills folder, for any other agent (100%). Repeatable.\","
  }
]
~~~~

### `/tmp/coverage-demo/bin/confirm.py`

~~~~python
#!/usr/bin/env python3
"""Run the project's whole documented test command against each variant that the installer
tests did not notice: once as an unprivileged user and once as root, each in the sandbox,
each in its own fresh copy of the checkout.

Usage: confirm.py [ID...]   (default: every variant recorded as survived)
"""

import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = Path("/tmp/coverage-demo")
PRISTINE = BASE / "copy"
OUT = BASE / "confirm"
COMMAND = ["python3", "-m", "unittest", "discover", "-s", "tests", "-v"]


def run(identifier, mode):
    folder = OUT / identifier / mode
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(PRISTINE, folder, ignore=shutil.ignore_patterns(".git", "__pycache__"), symlinks=True)
    shutil.copyfile(BASE / "mutation" / "src" / f"{identifier}.py", folder / "install.py")
    if mode == "user":
        subprocess.run(["chown", "-R", "65534:65534", str(folder)], check=True)
    sandbox = BASE / "bin" / ("sandbox-user.sh" if mode == "user" else "sandbox.sh")
    result = subprocess.run([str(sandbox), str(folder), *COMMAND], capture_output=True, text=True, timeout=600, check=False)
    output = result.stdout + result.stderr
    (OUT / identifier / f"{mode}.log").write_text(output)
    ran = re.search(r"^Ran (\d+) tests", output, re.MULTILINE)
    verdict = output.strip().splitlines()[-1]
    failed = sorted(set(re.findall(r"^(?:FAIL|ERROR): (\S+)", output, re.MULTILINE)))
    return {"id": identifier, "mode": mode, "exit": result.returncode, "ran": ran and int(ran.group(1)), "verdict": verdict, "failed": failed}


def main():
    rows = [json.loads(line) for line in (BASE / "mutation" / "results.jsonl").read_text().splitlines()]
    wanted = sys.argv[1:] or [row["id"] for row in rows if row["status"] == "survived"]
    OUT.mkdir(exist_ok=True)
    jobs = [(identifier, mode) for identifier in wanted for mode in ("user", "root")]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda job: run(*job), jobs))
    (OUT / "results.json").write_text(json.dumps(results, indent=1))
    for row in results:
        print(f"{row['id']} {row['mode']:4} exit={row['exit']} ran={row['ran']} {row['verdict']} {' '.join(row['failed'])}")


if __name__ == "__main__":
    main()
~~~~

### `/tmp/coverage-demo/bin/demo.sh`

~~~~sh
#!/bin/bash
# Show, for one variant of install.py that passed every test, what a user would see with the
# unchanged installer and with the variant. Run inside the sandbox as an unprivileged user:
#   sandbox-user.sh /tmp/coverage-demo bash bin/demo.sh <scenario>
# Every run uses a new temporary home under $TMPDIR. Checkouts are read from
# /tmp/coverage-demo/demo/checkouts/<orig|variant id>.
set -u
CHECKOUTS=/tmp/coverage-demo/demo/checkouts

tree() {
  # List what is under a folder: mode, path, and link target, with the temporary home shortened.
  find "$1" -mindepth 1 -printf '%M %p -> %l\n' 2>/dev/null | sed -e "s#$home#~#g" -e 's# -> $##' | sort -k2
}

run() {
  # run <checkout path> <args...>: run the installer under $home and print its exit status.
  local checkout=$1
  shift
  (cd "$home" && HOME="$home" python3 "$checkout/install.py" "$@") 2>&1 | sed -e "s#$home#~#g"
  echo "[exit ${PIPESTATUS[0]}]"
}

scenario=$1
case "$scenario" in
  symlinked-path)   variants="orig g001" ;;
  readonly-folder)  variants="orig g461" ;;
  agent-all)        variants="orig m01" ;;
  nested-via-link)  variants="orig m06" ;;
  skill-md-link)    variants="orig g329" ;;
  dot-dot-into)     variants="orig g245" ;;
  version-in-body)  variants="orig m07" ;;
  unreadable-only)  variants="orig g200" ;;
  locale)           variants="orig g130" ;;
  help)             variants="orig m09" ;;
  preview)          variants="orig m03 m04" ;;
  *) echo "unknown scenario $scenario"; exit 2 ;;
esac

for variant in $variants; do
  home=$(mktemp -d "$TMPDIR/demo-$scenario-$variant.XXXXXX")
  checkout=$CHECKOUTS/$variant
  echo "=== $scenario: $variant ==="
  case "$scenario" in
    symlinked-path)
      ln -s "$checkout" "$home/checkout-link"
      echo "--- python3 ~/checkout-link/install.py panel   (checkout-link is a symlink to the checkout)"
      run "$home/checkout-link" panel
      tree "$home/.agents"
      echo "--- cd ~/checkout-link && python3 install.py --dry-run triage"
      (cd "$home/checkout-link" && HOME="$home" python3 install.py --dry-run triage) 2>&1 | sed -e "s#$home#~#g"
      echo "[exit ${PIPESTATUS[0]}]"
      ;;
    readonly-folder)
      mkdir -p "$home/.claude/skills"
      chmod 555 "$home/.claude/skills"
      echo "--- ~/.claude/skills exists and is read-only (mode 555); python3 install.py panel"
      run "$checkout" panel
      tree "$home"
      chmod 755 "$home/.claude/skills"
      ;;
    agent-all)
      echo "--- fresh home; python3 install.py --agent all panel"
      run "$checkout" --agent all panel
      tree "$home"
      ;;
    nested-via-link)
      mkdir -p "$home/shared" "$home/.claude"
      ln -s "$home/shared" "$home/.claude/skills"
      echo "--- ~/.claude/skills is a symlink to ~/shared; python3 install.py --into ~/shared/sub panel"
      run "$checkout" --into "$home/shared/sub" panel
      tree "$home"
      rm -rf "$home/.agents" "$home/shared"
      mkdir -p "$home/shared"
      echo "--- same home, emptied; python3 install.py --into ~/shared/panel/extra panel"
      run "$checkout" --into "$home/shared/panel/extra" panel
      tree "$home"
      ;;
    skill-md-link)
      cp -R "$checkout" "$home/checkout"
      mv "$home/checkout/skills/panel/SKILL.md" "$home/other-SKILL.md"
      ln -s "$home/other-SKILL.md" "$home/checkout/skills/panel/SKILL.md"
      echo "--- skills/panel/SKILL.md is a symlink to a file outside the checkout; python3 install.py panel"
      run "$home/checkout" panel
      tree "$home/.agents"
      rm "$home/checkout/skills/panel/SKILL.md"
      echo "--- skills/panel/SKILL.md is missing; python3 install.py --dry-run panel"
      run "$home/checkout" --dry-run panel
      ;;
    dot-dot-into)
      mkdir -p "$home/elsewhere/deep"
      ln -s "$home/elsewhere/deep" "$home/x"
      echo "--- ~/x is a symlink to ~/elsewhere/deep; python3 install.py --no-detect --into ~/x/../other/skills panel"
      run "$checkout" --no-detect --into "$home/x/../other/skills" panel
      tree "$home"
      ;;
    version-in-body)
      cp -R "$checkout" "$home/checkout"
      file="$home/checkout/skills/panel/SKILL.md"
      grep -n 'workflow-version' "$file"
      sed -i '/^  workflow-version: "[0-9]*"$/d' "$file"
      printf '\nExample header line:\n\n  workflow-version: "3"\n' >> "$file"
      echo "--- panel/SKILL.md: version line removed from the header, same line added at the end of the body"
      grep -n 'workflow-version' "$file"
      run "$home/checkout" --dry-run panel
      ;;
    unreadable-only)
      mkdir "$home/.claude"
      chmod 300 "$home/.claude"
      echo "--- ~/.claude has mode 300 (write and search, no read); python3 install.py --dry-run panel"
      run "$checkout" --dry-run panel
      chmod 700 "$home/.claude"
      ;;
    locale)
      echo "--- PYTHONUTF8=0 PYTHONCOERCECLOCALE=0 LC_ALL=POSIX python3 install.py --dry-run coverage"
      (cd "$home" && HOME="$home" PYTHONUTF8=0 PYTHONCOERCECLOCALE=0 LC_ALL=POSIX python3 "$checkout/install.py" --dry-run coverage) 2>&1 | sed -e "s#$home#~#g" | cut -c1-220
      echo "[exit ${PIPESTATUS[0]}]"
      ;;
    help)
      echo "--- python3 install.py --help"
      (cd "$home" && HOME="$home" python3 "$checkout/install.py" --help) 2>&1 | tail -n 6 | cut -c1-200
      echo "[exit ${PIPESTATUS[0]}]"
      ;;
    preview)
      echo "--- python3 install.py --dry-run panel, then python3 install.py panel"
      run "$checkout" --dry-run panel
      run "$checkout" panel
      tree "$home"
      ;;
  esac
  echo
done
~~~~

### `/tmp/coverage-demo/proposed/audit_checks.py`

~~~~python
"""Throwaway checks for the audit report: the assertions it names, written out so they can be run.

Not part of the project and never copied into the checkout. Each test should pass with the
unchanged installer and fail with the matching variant. Run from a checkout copy, with that
copy's tests folder and this file's folder on PYTHONPATH:

    cd <copy> && PYTHONPATH=<copy>/tests:/tmp/coverage-demo/proposed \
        python3 -m unittest -v -k test_gap audit_checks
"""

import os
import re
import unittest
from unittest.mock import patch

import install
import test_install


class Proposed(test_install.InstallerTests):
    # The inherited tests are left out of each run by selecting with -k test_gap.

    def test_gap1_script_path_through_a_symlink(self):
        alias = self.home / "checkout link"
        alias.symlink_to(self.repo, target_is_directory=True)
        self.cli("panel", repo=alias)
        self.assertLinked(self.dest, ["panel"])

    def test_gap2_agent_all_on_a_fresh_home(self):
        self.cli("--agent", "all", "panel")
        self.assertLinked(self.claude_dest, ["panel"])
        self.assertLinked(self.antigravity_dest, ["panel"])

    @unittest.skipIf(os.geteuid() == 0, "Permissions do not apply to root")
    def test_gap3_existing_read_only_skills_folder(self):
        self.claude_dest.mkdir(parents=True)
        self.claude_dest.chmod(0o555)
        self.addCleanup(self.claude_dest.chmod, 0o755)
        self.refused("panel", message=f"because {self.claude_dest} is not writable")
        self.assertFalse(self.dest.exists())

    def test_gap3_existing_skills_folder_denied_through_os_access(self):
        self.claude_dest.mkdir(parents=True)
        real_access = os.access

        def access(path, mode):
            return path != self.claude_dest and real_access(path, mode)

        with patch.object(install.os, "access", access):
            with self.assertRaisesRegex(ValueError, f"because {re.escape(str(self.claude_dest))} is not writable"):
                self.run_install(["panel"], [self.dest, self.claude_dest])
        self.assertFalse(self.dest.exists())

    def test_gap4_skill_file_that_is_a_symlink_or_missing(self):
        file = self.repo / "skills" / "panel" / "SKILL.md"
        outside = self.home / "other-SKILL.md"
        file.rename(outside)
        file.symlink_to(outside)
        self.refused("panel", message=f"Expected a regular file in this checkout at {file}")
        self.assertFalse(self.dest.exists())
        file.unlink()
        self.refused("panel", message=f"Expected a regular file in this checkout at {file}")
        self.assertFalse(self.dest.exists())

    def test_gap5_help_exits_cleanly(self):
        self.assertIn("usage:", self.cli("--help"))

    def test_gap6_into_a_folder_under_a_symlinked_skills_folder(self):
        shared = self.home / "shared"
        shared.mkdir()
        self.claude_dest.parent.mkdir()
        self.claude_dest.symlink_to(shared, target_is_directory=True)
        self.refused("--into", str(shared / "sub"), "panel", message=f"is inside {self.claude_dest}")
        self.assertFalse(self.dest.exists())
        self.assertEqual(list(shared.iterdir()), [])

    def test_gap7_dot_dot_after_a_symlink_in_into(self):
        (self.home / "elsewhere" / "deep").mkdir(parents=True)
        (self.home / "x").symlink_to(self.home / "elsewhere" / "deep", target_is_directory=True)
        self.cli("--no-detect", "--into", f"{self.home}/x/../other/skills", "panel")
        self.assertLinked(self.home / "other" / "skills", ["panel"])
        self.assertFalse((self.home / "elsewhere" / "other").exists())

    def version_line(self, file):
        return re.search(r'(?m)^  workflow-version: "[0-9]+"\n', file.read_text(encoding="utf-8")).group()

    def test_gap8_version_line_only_in_the_body(self):
        file = self.repo / "skills" / "panel" / "SKILL.md"
        line = self.version_line(file)
        text = file.read_text(encoding="utf-8")
        file.write_text(text.replace(line, "", 1) + "\nExample header line:\n\n" + line, encoding="utf-8")
        self.refused("panel", message=f"Missing workflow version in {file}")

    def test_gap8_version_line_commented_out_in_the_header(self):
        file = self.repo / "skills" / "panel" / "SKILL.md"
        line = self.version_line(file)
        text = file.read_text(encoding="utf-8")
        file.write_text(text.replace(line, "  # " + line.strip() + "\n", 1), encoding="utf-8")
        self.refused("panel", message=f"Missing workflow version in {file}")

    @unittest.skipIf(os.geteuid() == 0, "Permissions do not apply to root")
    def test_gap9_settings_folder_with_search_but_no_read_access(self):
        claude = self.claude_dest.parent
        claude.mkdir()
        claude.chmod(0o300)
        self.addCleanup(claude.chmod, 0o700)
        output = self.cli("--dry-run", "panel")
        self.assertLine(output, "Skipped folder", f"{self.claude_dest} (cannot read {claude} or a folder above it")
        self.assertNotIn(str(self.claude_dest / "panel"), output)

    def test_gap9_read_access_denied_through_os_access(self):
        claude = self.claude_dest.parent
        claude.mkdir()
        real_access = os.access

        def access(path, mode):
            return not (path == claude and mode & os.R_OK) and real_access(path, mode)

        with patch.object(install.os, "access", access):
            self.assertEqual(install.detect_agents(self.home), ([], {"claude": claude}))
~~~~
