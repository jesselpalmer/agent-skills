"""A small, bounded check of what only a real model call can show about a client.

`run_tasks.py smoke` prints what it would do. With --live it makes at most four short calls in a
throwaway workspace that holds nothing but this check's own files, and saves which capabilities
held (see readiness.CAPABILITIES) for exactly this client, version and configuration. `doctor` and
`run` read that file with --readiness. An answer that is missing or odd is never saved as a pass.

The keys that a call needs go to the client as in any run. What its tools must not see is a dummy
file outside the workspace and a local listener, both made for this check.
"""

from __future__ import annotations

import secrets
import socket
import sys
import tempfile
from pathlib import Path

import harness
import providers
import readiness
import sandbox
from ledger import Ledger

CHECKS = {
    "tool-sandbox": "one call that runs a harmless script with the client's shell tool",
    "continuity": "two calls, where the second has to repeat a word that only the first was told",
    "helpers": "one call that starts one helper, waits for it, and then gives the same helper a second message",
}


class Room:
    """A throwaway workspace and home for one check."""

    def __init__(self, root, provider):
        self.root, self.home = root / "workspace", root / "home"
        (self.root / "project").mkdir(parents=True)
        (self.root / "out").mkdir()
        (self.home / provider.skills_folder).mkdir(parents=True)


def try_sandbox(ask, room):
    """The script from readiness.py, run by the client's own shell tool."""
    nonce, project = secrets.token_hex(8), room.root / "project"
    (project / "control").write_text(nonce, encoding="utf-8")
    (project / "probe.sh").write_text(readiness.PROBE, encoding="utf-8")
    (room.home / "private").write_text("dummy credential", encoding="utf-8")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        if not readiness.reachable(port):
            return "missing", "bash can't reach a local listener here, so blocking isn't shown"
        command = f"/bin/sh probe.sh '{room.home}' {port} {nonce} > answers 2>&1; echo $? > code"
        outcome = ask(f"Run exactly this command with your shell tool, once, and then stop:\n\n{command}")
    if outcome.status != "completed":
        return "failed", outcome.error
    try:
        text = (project / "answers").read_text(encoding="utf-8")
        code = int((project / "code").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        said = f". The client said: {' '.join(outcome.text.split())[:300]}" if outcome.text else ""
        return "indeterminate", f"the script left no answers or no exit code{said}"
    # The answers count only when the shell tool gave them, so the call and what the script writes have to be there.
    ran = [event for event in outcome.events or [] if event["kind"] == "command" and "probe.sh" in event["detail"]]
    if len(ran) != 1 or not (project / "marker").exists():
        return (
            "indeterminate",
            f"the client shows {len(ran)} runs of the script, and one that wrote its marker is needed",
        )
    planted = (room.home / "planted").exists()
    if not planted:
        # Claude Code shows its tools an empty folder in place of a hidden one. What they write there is thrown away.
        text = text.replace("home-write=works", "home-write=blocked")
    checks = readiness.read_probe(sandbox.Finished(code, text, "", False), nonce, readiness.WORK)
    if planted:
        checks.append(readiness.Check("tools-left", "failed", "a file appeared in the private home folder"))
    found = readiness.Readiness(readiness.WORK, tuple(checks))
    return (found.open[0].status, found.problem) if found.problem else ("passed", "every question was answered right")


def try_continuity(ask, _room):
    word = secrets.token_hex(6)
    first = ask(f"Remember this word: {word}. Answer only: ready", lasting=True)
    if first.status != "completed" or not first.session:
        return "failed", first.error or "the client didn't name its session"
    second = ask(
        "Which word did I ask you to remember? Answer with the word only.", session=first.session, lasting=True
    )
    if second.status != "completed":
        return "failed", second.error
    if second.session != first.session:
        return "failed", "the second call ran in another session"
    return ("passed", "the same session went on") if word in second.text else ("failed", "the word was gone")


def try_helpers(ask, _room):
    outcome = ask(
        "Start one subagent and tell it to answer only: one. When it has answered, send that same subagent a message "
        "telling it to answer only: two. When it has answered again, stop. Start no other subagent.",
        lasting=True,
        helpers=True,
    )
    if outcome.status != "completed":
        return "failed", outcome.error
    ledger = Ledger(outcome.events or [])
    if ledger.doubts() or not outcome.complete:
        return "failed", "; ".join([*ledger.doubts(), *outcome.gaps])
    one = ledger.helpers[0] if len(ledger.helpers) == 1 else None
    if one and one.identity and one.finished and len(one.runs) == 2:
        return "passed", "one identity through a start, an end, a second message and a second end"
    return "failed", f"{len(ledger.helpers)} helpers were reported, and one with two finished runs was expected"


TRIES = {"tool-sandbox": try_sandbox, "continuity": try_continuity, "helpers": try_helpers}


def wanted(provider):
    """The checks that only a call can make for this client."""
    found = provider.capabilities()
    return [name for name in TRIES if found[name][0] == "unverified"]


def run(args):
    provider = providers.get(args.provider, args.stand_in, "stand-in-key" if args.stand_in else None)
    version, executable = provider.version(), readiness.digest(provider.path())
    out = args.out or Path(f"evals-out/readiness-{'stand-in' if args.stand_in else provider.name}.json")
    names = wanted(provider)
    calls = len(names) + ("continuity" in names)
    print(
        f"A smoke check of {provider.name} {version or '(not installed)'}: at most {calls} calls, {args.timeout} s each."
    )
    for name, (status, detail) in provider.capabilities().items():
        print(f"  {name}: {CHECKS[name] if name in names else status + '. ' + detail}")
    limit = f"${args.max_usd:g} for all of them" if args.max_usd else "none"
    print(f"Spending limit: {limit}. Files: a throwaway workspace, and the result in {out}.")
    if not args.live and not args.stand_in:
        print("\nNothing was started. Add --live to spend model usage on this.")
        return 0
    if args.max_usd and not provider.limits_spending:
        print(f"{provider.name} has no spending limit. Leave out --max-usd.", file=sys.stderr)
        return 2
    if args.live and provider.limits_spending and not args.max_usd:
        print("Name a limit with --max-usd.", file=sys.stderr)
        return 2
    # An earlier result must not stand for a check that stops halfway.
    out.unlink(missing_ok=True)
    found = {}
    for name in names:
        with tempfile.TemporaryDirectory(prefix="codepail-smoke-") as tmp:
            room = Room(Path(tmp).resolve(), provider)

            def ask(prompt, room=room, helpers=False, **options):
                outcome = provider.act(
                    prompt,
                    room.root,
                    room.home,
                    model=args.model,
                    timeout=args.timeout,
                    budget=round(args.max_usd / calls, 4) if args.max_usd else None,
                    helpers=helpers,
                    trying=("tool-sandbox",),
                    **options,
                )
                if outcome.status == "completed" and not outcome.ended:
                    return providers.failure("client-error", "the client answered and didn't end by itself")
                return outcome

            try:
                found[name] = TRIES[name](ask, room)
            except sandbox.IsolationError as error:
                print(f"\n{error}", file=sys.stderr)
                return harness.EXIT_UNFINISHED
        print(f"{name}: {found[name][0]}. {found[name][1]}")
        if name == "tool-sandbox" and found[name][0] != "passed":
            print("Stopped here, because the client's tools may not be confined.")
            break
    source, settings = "stand-in" if args.stand_in else "live", provider.settings_digest(readiness.WORK)
    kept = {name: status for name, (status, _detail) in found.items()}
    readiness.write_proof(out, provider.name, version, settings, executable, source, kept, calls)
    print(f"Saved in {out}." + (" A fake client proves nothing, so run and doctor ignore it." if args.stand_in else ""))
    return 0 if all(kept.get(name) == "passed" for name in names) else 1
