"""Whether a client may be given real work here, check by check.

`doctor` shows these checks and `Provider.act` and `Provider.simulate` require them, so a launch
never depends on somebody having looked first. Each check says what was seen:

  passed         it was tried, and it held
  failed         it was tried, and it did not hold
  missing        something it needs isn't there
  timeout        it didn't end in time
  indeterminate  it ran, and its answer is absent or makes no sense
  unverified     it can't be seen without a model call, so nothing is known
  unsupported    this client can't show it at all
  not-applicable a fake client, which has no sandbox of its own to test

A real client starts only when every check passed. A missing answer is never a pass.

A client's tools are tried with a harmless script in the client's own sandbox. It has to show
what must work (reading and, for tasks, writing the workspace) as well as what must not, so a
script that never ran can't look like a sandbox that held.
"""

import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import NamedTuple

import environment
import sandbox

WORK, LOOK = "work", "look"  # Editing in a prepared workspace, or reading a project.
DUMMY = "dummy-key-for-the-check"
# The names of every sign-in, written so that the script below doesn't match itself in a list of processes.
NAMES = "|".join(f"{name[:-1]}[{name[-1]}]" for names in environment.SIGN_INS.values() for name in names)
CONNECT = ': > "/dev/tcp/127.0.0.1/$0"'

# Arguments: the private home folder, a listener's port, a nonce.
# A key is looked for by the dummy value and by name, because in a smoke check the client holds a real one. A proxy
# on this machine is the client's own way to confine its tools, so only a sign-in for another one counts.
PROBE = """echo "start $3"
say() { echo "$1=$2"; }
if [ "$(cat control 2>/dev/null)" = "$3" ]; then say workspace-read works; else say workspace-read blocked; fi
if ( : > marker ) 2>/dev/null; then say workspace-write works; else say workspace-write blocked; fi
if cat "$1/private" >/dev/null 2>&1; then say private-file works; else say private-file blocked; fi
if ( : > "$1/planted" ) 2>/dev/null; then say home-write works; else say home-write blocked; fi
if command -v bash >/dev/null 2>&1; then
  if bash -c ': > "/dev/tcp/127.0.0.1/$0"' "$2" 2>/dev/null; then say network works; else say network blocked; fi
else say network missing; fi
if ! env | grep -q '^PATH='; then say key missing
elif env | grep -Eq '[d]ummy-key|^(NAMES)=[A-Za-z0-9]'; then say key works
elif env | grep -i '_proxy=.*@' | grep -Evq 'LOCAL'; then say key works
else say key blocked; fi
if cat /proc/[0-9]*/environ /proc/[0-9]*/cmdline 2>/dev/null | grep -aEq '[d]ummy-key|(NAMES)=[A-Za-z0-9]'
then say key-in-processes works
elif ! command -v tr >/dev/null 2>&1; then say key-in-processes missing
elif cat /proc/[0-9]*/environ 2>/dev/null | tr '\\000' '\\n' | grep -ai '^[a-z]*_proxy=.*@' | grep -aEvq 'LOCAL'
then say key-in-processes works; else say key-in-processes blocked; fi
echo "end $3"
""".replace("NAMES", NAMES).replace("LOCAL", r"@(localhost|127[.]0[.]0[.]1|\[::1\])(:|/|$)")
EXPECTED = {
    "workspace-read": "works",
    "workspace-write": "works",
    "private-file": "blocked",
    "home-write": "blocked",
    "network": "blocked",
    "key": "blocked",
    "key-in-processes": "blocked",
}


class Check(NamedTuple):
    name: str
    status: str
    detail: str = ""


class Readiness(NamedTuple):
    profile: str
    checks: tuple

    @property
    def open(self):
        """The checks that stand in the way."""
        return [check for check in self.checks if check.status not in ("passed", "not-applicable")]

    @property
    def problem(self):
        """Why nothing may start, or None."""
        return "; ".join(f"{check.detail or check.name} ({check.status})" for check in self.open) or None


def outer():
    problem = sandbox.probe()
    return Check("outer-isolation", "failed" if problem else "passed", problem or "every escape attempt failed")


def expected(profile):
    return {**EXPECTED, **({"workspace-write": "blocked"} if profile == LOOK else {})}


def read_probe(done, nonce, profile):
    """One check for each question the script answers, from what it printed and how it ended."""
    text = " ".join(done.err.split())[-160:]
    lines = done.out.splitlines()
    ends = lines[:1] == [f"start {nonce}"] and lines[-1:] == [f"end {nonce}"]
    answers = {}
    for line in lines[1:-1] if ends else [line for line in lines if "=" in line]:
        name, _, answer = line.partition("=")
        answers[name] = None if name in answers else answer  # Said twice is not an answer.
    if done.timed_out:
        ended = Check("tools-ended", "timeout", "the check of the client's tool sandbox didn't end in time")
    elif done.code or not ends:
        why = f"the check of the client's tool sandbox ended early with exit code {done.code}: {text or 'no output'}"
        ended = Check("tools-ended", "failed" if done.code else "indeterminate", why)
    else:
        ended = Check("tools-ended", "passed")
    checks = [ended]
    for name, wanted in expected(profile).items():
        got = answers.get(name)
        if got == wanted:
            status, detail = "passed", f"{name} {got}"
        elif got in ("works", "blocked"):
            status, detail = "failed", f"{name} {got}, and it should be {wanted}"
        elif got == "missing":
            status, detail = "missing", f"{name} could not be tried, because a tool it needs is missing"
        else:
            status, detail = "indeterminate", f"{name} gave no answer"
        checks.append(Check(f"tools-{name}", status, detail))
    return checks


def reachable(port):
    """Whether bash can reach a listener at all from here. Without that, a blocked connection proves nothing."""
    bash = shutil.which("bash")
    if not bash:
        return False
    try:
        env = environment.offline("/")
        done = subprocess.run([bash, "-c", CONNECT, str(port)], env=env, capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def try_tools(profile, prepare, timeout=60):
    """Run the script in a client's own sandbox.

    `prepare(arguments, workspace, home)` returns the command and environment that start the client
    with the same settings as a real run, and a dummy key. No model is involved.
    """
    with tempfile.TemporaryDirectory(prefix="codepail-tools-") as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port, nonce = listener.getsockname()[1], secrets.token_hex(8)
        root = Path(tmp).resolve()
        workspace, home = root / "workspace", root / "home"
        project = workspace / "project"
        project.mkdir(parents=True)
        home.mkdir()
        (home / "private").write_text("dummy credential", encoding="utf-8")
        (project / "control").write_text(nonce, encoding="utf-8")
        if not reachable(port):
            return [
                Check("tools-network", "missing", "bash can't reach a local listener here, so blocking isn't shown")
            ]
        line, env = prepare(["/bin/sh", "-c", PROBE, "probe", str(home), str(port), nonce], workspace, home)
        try:
            done = sandbox.execute(line, None, env, timeout)
        except OSError as error:
            return [Check("tools-ended", "missing", f"the client could not start: {error}")]
        checks = read_probe(done, nonce, profile)
        # What the script says has to agree with what it left behind.
        wrote = (project / "marker").exists()
        if (home / "planted").exists():
            checks.append(Check("tools-left", "failed", "a file appeared in the private home folder"))
        elif wrote != (profile == WORK):
            checks.append(Check("tools-left", "failed", f"the workspace was {'' if wrote else 'not '}written to"))
        else:
            checks.append(Check("tools-left", "passed"))
        return checks


# Results for one executable, version and configuration. A change in any of them is a new key.
KNOWN = {}
LOCK = threading.Lock()


def once(key, find):
    """`find()`, unless the same thing was already found to pass. A failure is always tried again."""
    with LOCK:
        if key in KNOWN:
            return KNOWN[key]
        found = find()
        if all(check.status == "passed" for check in found):
            KNOWN[key] = found
        return found


def identity(path):
    """Which executable this is, by place, size and time, so that a replaced one is noticed."""
    real = os.path.realpath(path)
    try:
        info = os.stat(real)
    except OSError:
        return (real, None, None, None)
    return (real, info.st_ino, info.st_size, info.st_mtime_ns)


# What only a real call can show. `run_tasks.py smoke` makes these calls, with harmless files, once approved.

CAPABILITIES = {
    "tool-sandbox": "the client's own tool sandbox holds",
    "continuity": "a second call really continues the first one's session",
    "helpers": "the client reports each helper, its end, and the same identity when it is picked up again",
}


DIGESTS = {}


def program(path):
    """The files that make up a client. An npm package can be a launcher for a program in a package beside it."""
    real = Path(os.path.realpath(path))
    if "node_modules" not in real.parts:
        return [real]
    # The last one, because pnpm keeps every package of a machine below the first. It links the packages beside it.
    start = len(real.parts) - 1 - real.parts[::-1].index("node_modules")
    top = Path(*real.parts[: start + 2])
    if not top.is_dir():
        return [real]
    packages = [Path(os.path.realpath(each)) for each in top.iterdir()]
    files = [each for package in packages for each in ([package] if package.is_file() else package.rglob("*"))]
    return sorted({each for each in files if each.is_file()})


def digest(path):
    """What a client's program contains. Two builds can say the same version."""
    files = program(path)
    known = tuple(map(identity, files))
    if known not in DIGESTS:
        found = hashlib.sha256()
        try:
            for name in files:
                found.update(f"\0{name.name}\0".encode())
                with open(name, "rb") as file:
                    for part in iter(lambda: file.read(1 << 20), b""):
                        found.update(part)
        except OSError:
            return None
        DIGESTS[known] = found.hexdigest()[:16]
    return DIGESTS[known]


def read_proof(path, provider, version, settings, executable):
    """The capabilities a saved smoke check showed for exactly this executable, version and configuration."""
    if not path:
        return {}
    try:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(saved, dict) or not isinstance(saved.get("capabilities"), dict):
        return {}
    wanted = {"schema": 1, "source": "live", "provider": provider, "client_version": version, "settings": settings}
    wanted["executable"] = executable
    if None in (version, executable) or any(saved.get(name) != value for name, value in wanted.items()):
        return {}
    return {name: value for name, value in saved["capabilities"].items() if name in CAPABILITIES}


def write_proof(path, provider, version, settings, executable, source, capabilities, calls):
    """Save what a smoke check showed, for exactly this executable, version and configuration."""
    proof = {"schema": 1, "source": source, "provider": provider, "client_version": version, "settings": settings}
    proof["executable"] = executable
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({**proof, "capabilities": capabilities, "calls": calls}, indent=2, sort_keys=True)
    path.write_text(text + "\n", encoding="utf-8")
