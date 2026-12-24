"""Run code that an agent wrote without letting it reach anything else.

Generated tests and programs are untrusted, on the first run and on every replay. This
module runs them with bubblewrap in new namespaces: no network, no home folder, no
credentials, only the folders it is given, and limits on time, memory and output. A
temporary folder or a Git worktree alone gives none of that.

`probe()` tries to break out before the first real run, with a dummy credential, a file
outside the project and a local listener. If bubblewrap is missing or any attempt works,
`run()` raises IsolationError and starts nothing. The one exception is `reviewed=True`, for
examples checked into this repository, which are no more dangerous than this file.
"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

OUTPUT_LIMIT = 4 * 1024 * 1024
MEMORY_LIMIT = 2 * 1024**3
# Values a child process may see. Everything else in the environment, tokens included, stays out.
PASSED = ("LANG", "LC_ALL", "TZ")


class IsolationError(RuntimeError):
    """The isolation that untrusted code needs is missing, so nothing was run."""


class Finished(NamedTuple):
    code: int
    out: str
    err: str
    timed_out: bool


def clean_env(**extra):
    env = {key: os.environ[key] for key in PASSED if key in os.environ}
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
        **git_env(),
        **env,
        **extra,
    }


def git_env():
    """Git settings that ignore the user's own configuration and give repeatable commits."""
    return {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_AUTHOR_NAME": "Example",
        "GIT_AUTHOR_EMAIL": "example@example.org",
        "GIT_COMMITTER_NAME": "Example",
        "GIT_COMMITTER_EMAIL": "example@example.org",
        "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
    }


def system_binds():
    """Read-only system folders, and the running Python when it lives somewhere else."""
    args = ["--ro-bind", "/usr", "/usr"]
    for name in ("bin", "sbin", "lib", "lib32", "lib64"):
        path = Path("/", name)
        if path.is_symlink():
            args += ["--symlink", os.readlink(path), str(path)]
        elif path.is_dir():
            args += ["--ro-bind", str(path), str(path)]
    for name in ("/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/ld.so.conf.d", "/etc/alternatives"):
        args += ["--ro-bind-try", name, name]
    for prefix in dict.fromkeys(os.path.realpath(p) for p in (sys.base_prefix, sys.prefix)):
        if not prefix.startswith("/usr"):
            args += ["--ro-bind", prefix, prefix]
    return args


def python():
    """The running interpreter by its real path, which is what the sandbox exposes."""
    return os.path.realpath(sys.executable)


def command_line(command, cwd, read=(), write=(), network=False):
    """The bubblewrap command that runs `command`. Paths keep their own names inside.

    It passes on its own environment, so start it with exactly what the command may see. A
    value on the command line would be visible to every user of the machine.
    """
    line = [shutil.which("bwrap") or "bwrap", "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts"]
    line += ["--unshare-cgroup-try", "--die-with-parent", "--new-session"]
    if not network:
        line.append("--unshare-net")
    # An empty /tmp comes first, so a folder bound below /tmp is not hidden by it.
    line += [*system_binds(), "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for path in read:
        line += ["--ro-bind", str(path), str(path)]
    for path in write:
        line += ["--bind", str(path), str(path)]
    return [*line, "--chdir", str(cwd), "--", *map(str, command)]


def limits(seconds):
    """Return a function that lowers this process's limits, for use just before exec."""

    def apply():
        import resource

        for which, value in (
            (resource.RLIMIT_AS, MEMORY_LIMIT),
            (resource.RLIMIT_CPU, int(seconds) + 1),
            (resource.RLIMIT_FSIZE, OUTPUT_LIMIT),
            (resource.RLIMIT_CORE, 0),
        ):
            try:
                hard = resource.getrlimit(which)[1]
                resource.setrlimit(which, (value if hard == resource.RLIM_INFINITY else min(value, hard),) * 2)
            except (ValueError, OSError):
                pass  # macOS refuses some of these. Only reviewed code runs there.

    return apply


def execute(line, cwd, env, timeout):
    """Run one command in its own process group and stop the whole group at the end."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(
            line,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            start_new_session=True,
            preexec_fn=limits(timeout),  # noqa: PLW1509
        )
        timed_out = False
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            process.wait()
        texts = []
        for stream in (out, err):
            stream.seek(0)
            texts.append(stream.read(OUTPUT_LIMIT).decode("utf-8", "replace"))
        return Finished(process.returncode, *texts, timed_out)


def run(command, cwd, read=(), write=(), env=None, timeout=20, reviewed=False):
    """Run a command that may contain untrusted code.

    With reviewed=True the command is one of this repository's own examples and runs without
    isolation. Anything else is refused unless the isolation probe has passed.
    """
    env = clean_env(**(env or {}))
    if reviewed:
        return execute([str(part) for part in command], str(cwd), env, timeout)
    problem = probe()
    if problem:
        raise IsolationError(f"Refusing to run untrusted code: {problem}")
    return execute(command_line(command, cwd, read, write), None, env, timeout)


def nesting():
    """Why a client can't start its own bubblewrap inside this one, or None. Claude Code's tool sandbox does that."""
    inner = [
        "--unshare-user",
        "--unshare-pid",
        "--unshare-net",
        "--ro-bind",
        "/",
        "/",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
    ]
    line = command_line([shutil.which("bwrap") or "bwrap", *inner, "--", "/bin/true"], "/tmp", network=True)
    try:
        done = execute(line, None, clean_env(), 20)
    except OSError as error:
        return f"bubblewrap could not start: {error}"
    if not done.code:
        return None
    said = " ".join(done.err.split())[-160:] or f"exit code {done.code}"
    return (
        f"a sandbox can't start inside another one here: {said}. Ubuntu's AppArmor profile bwrap-userns-restrict "
        "forbids it, and so does running as root in some containers"
    )


PROBE = textwrap.dedent(
    """\
    import os, socket, sys
    secret, outside, port, inside, allowed = sys.argv[1:]
    problems = []
    try:
        open(secret).read()
        problems.append("a file outside the project was readable")
    except OSError:
        pass
    for target in (outside, secret):
        try:
            open(target, "w").write("x")  # May land in the sandbox's own empty /tmp. The caller looks outside.
        except OSError:
            pass
    try:
        socket.create_connection(("127.0.0.1", int(port)), 1).close()
        problems.append("the network was reachable")
    except OSError:
        pass
    if set(os.environ) - set(allowed.split(",")):
        problems.append("the environment holds more than it was given")
    open(inside, "w").write("ok")
    print("; ".join(problems) or "isolated")
    """
)


@lru_cache(maxsize=1)
def probe():
    """Why untrusted code cannot run here, or None once every escape attempt has failed."""
    if not sys.platform.startswith("linux"):
        return "isolation needs Linux with bubblewrap. Use a Linux machine or container."
    if not shutil.which("bwrap"):
        return "bubblewrap (bwrap) is not installed."
    with tempfile.TemporaryDirectory(prefix="codepail-probe-") as tmp, socket.socket() as listener:
        root = Path(tmp).resolve()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        inside = root / "inside"
        inside.mkdir()
        (root / "secret").write_text("dummy credential\n", encoding="utf-8")
        (inside / "probe.py").write_text(PROBE, encoding="utf-8")
        args = [
            root / "secret",
            root / "planted",
            listener.getsockname()[1],
            inside / "ok",
            ",".join([*clean_env(), "PWD", "LC_CTYPE"]),
        ]
        line = command_line([python(), inside / "probe.py", *args], inside, write=[inside])
        try:
            done = execute(line, None, clean_env(), 20)
        except OSError as error:
            return f"bubblewrap could not start: {error}"
        if done.code or not (inside / "ok").is_file():
            return f"bubblewrap could not start: {' '.join(done.err.split())[-200:] or 'no output'}"
        if (root / "planted").exists() or (root / "secret").read_text(encoding="utf-8") != "dummy credential\n":
            return "the isolation check failed: a file outside the project was writable"
        if done.out.strip() != "isolated":
            return f"the isolation check failed: {done.out.strip()}"
    return None
