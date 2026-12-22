"""Who the helpers of a run were, and which of them provably finished.

It reads the ordered events of a run (providers.py makes them). These concern helpers:

  agent           a call `id` that starts a helper, told `detail`. `agent` is its identity, if known
  agent-launched  the client said that the helper of call `id` now runs in the background
  agent-resume    a call `id` that hands more work to the helper `agent`. `started` when it went on.
                  Without that it is a message `to` a helper, which may be at work
  agent-end       the run of call `id` ended: completed, failed, stopped, not-started or unclear

Three names are kept apart. A call ID names one tool call. An identity names one helper, however
many calls reach it. A helper's own events carry the call ID that first started it as `actor`.

A helper counts as finished only when one start is tied to one successful end and nothing
contradicts it. Whatever is odd goes in `problems` and is never settled in anyone's favor.
"""

from __future__ import annotations

from typing import NamedTuple


class Run(NamedTuple):
    """One stretch of work by a helper, from its start or resumption to its end."""

    call: str
    start: int  # Places in the event list.
    end: int | None
    outcome: str | None
    result: str
    source: str | None


class Helper:
    def __init__(self, call, identity, prompt, start, refs):
        self.call, self.identity, self.prompt = call, identity, prompt
        self.runs = [Run(call, start, None, None, "", None)]
        self.names = {call}  # Every call ID that turned out to be this helper.
        self.resumed = []  # (place, message) of each time it was picked up again.
        self.messages = []  # (place, message) of everything else it was told.
        self.title = None  # The name that the lead gave it, which a message may be sent to.
        self.acts = []  # Places of its own commands, edits and reads.
        self.problems = []
        self.refs = refs

    @property
    def started(self):
        """Whether it ran at all. A start that failed without any sign of life did not."""
        return any(run.outcome != "not-started" for run in self.runs) or bool(self.acts)

    @property
    def finished(self):
        """Whether every stretch of its work provably ended well."""
        return not self.problems and all(run.outcome == "completed" for run in self.runs)

    @property
    def broken(self):
        """Whether it provably did not finish."""
        return not self.problems and any(run.outcome in ("failed", "stopped", "not-started") for run in self.runs)

    @property
    def first(self):
        return self.runs[0].start

    @property
    def last(self):
        """Where its last work ended, or None while that isn't known."""
        return None if any(run.end is None for run in self.runs) else max(run.end for run in self.runs)


class Ledger:
    def __init__(self, events):
        self.helpers, self.problems = [], []
        self.by_call, self.by_identity, self.strangers = {}, {}, set()
        self.sent, self.refused = [], set()  # Messages, and the calls that reached nobody.
        for place, event in enumerate(events):
            kind, call = event.get("kind"), event.get("id")
            if kind == "agent":
                self.start(place, event, call)
            elif kind == "agent-launched":
                self.meet(self.by_call.get(call), event)
            elif kind == "agent-resume":
                self.resume(place, event, call)
            elif kind == "agent-end":
                self.finish(place, event, call)
            elif event.get("actor", "lead") != "lead":
                self.act(place, event)
        for place, event in self.sent:
            self.tell(place, event)

    def start(self, place, event, call):
        identity = event.get("agent")
        known = self.by_call.get(call) or (self.by_identity.get(identity) if identity else None)
        if known:
            # A second name for one helper, or one call reported twice. Neither makes another helper.
            known.problems.append(f"{call} started again under the identity of {known.call}")
            known.names.add(call)
            self.by_call[call] = known
            return
        helper = Helper(call, identity, str(event.get("detail", "")), place, event.get("refs"))
        helper.title = event.get("name")
        if not call:
            helper.problems.append("it has no ID")
        if event.get("conflict"):
            helper.problems.append(f"it has two identities: {event['conflict']}")
        self.helpers.append(helper)
        self.by_call[call] = helper
        if identity:
            self.by_identity[identity] = helper

    def meet(self, helper, event):
        """Check an event's identity against the helper it belongs to, or learn it."""
        identity = event.get("agent")
        if helper is None or not identity:
            return
        if helper.identity is None:
            helper.identity = identity
            other = self.by_identity.setdefault(identity, helper)
            if other is not helper:
                for one in (other, helper):
                    one.problems.append(f"{helper.call} and {other.call} are the same helper")
        elif helper.identity != identity:
            helper.problems.append(f"it has two identities: {helper.identity} and {identity}")

    def resume(self, place, event, call):
        """More work for a helper. Only its identity counts, never the name that a message was sent to."""
        if not event.get("started"):
            self.sent.append((place, event))
            return
        helper = self.by_identity.get(event.get("agent"))
        if helper is None:
            self.problems.append(f"{call} picked up a helper that was never seen to start")
            return
        helper.runs.append(Run(call, place, None, None, "", None))
        helper.resumed.append((place, str(event.get("detail", ""))))
        helper.names.add(call)
        self.by_call[call] = helper

    def tell(self, place, event):
        """A message that started nothing. Who got it matters, because it may have said what a reviewer must not hear."""
        if event.get("id") in self.refused:
            return
        names = {event.get("agent"), event.get("to")} - {None}
        reached = [one for one in self.helpers if names & {one.identity, one.call, one.title}]
        for helper in reached:
            helper.messages.append((place, str(event.get("detail", ""))))
        # What a helper writes to its lead is no message to a helper.
        if not reached and event.get("actor", "lead") == "lead":
            self.problems.append(f"{event.get('id')} sent a message to a helper that can't be told")

    def finish(self, place, event, call):
        helper = self.by_call.get(call)
        if helper is None:
            if event.get("outcome") == "not-started":
                self.refused.add(call)
            else:
                self.problems.append(f"{call} ended without a start")
            return
        self.meet(helper, event)
        index = next((n for n in reversed(range(len(helper.runs))) if helper.runs[n].call == call), None)
        if index is None:
            return
        run, outcome, source = helper.runs[index], event.get("outcome"), event.get("source")
        if run.end is not None:
            # A client may say it once as a result and once as a notice. Anything else is a contradiction.
            if source in (None, run.source) or outcome != run.outcome:
                helper.problems.append(f"{call} ended more than once")
            return
        if outcome not in ("completed", "failed", "stopped", "not-started"):
            helper.problems.append(f"{call} has an end that doesn't say how it went")
        result = str(event.get("result") or "")
        helper.runs[index] = run._replace(end=place, outcome=outcome, result=result, source=source)

    def act(self, place, event):
        helper = self.by_call.get(event["actor"])
        if helper is None:
            if event["actor"] not in self.strangers:
                self.strangers.add(event["actor"])
                self.problems.append(f"{event['actor']} worked without a start")
            return
        helper.acts.append(place)
        if all(run.end is not None for run in helper.runs):
            helper.problems.append(f"{helper.call} went on after its recorded end")

    def who(self, actor):
        """The helper that an event's `actor` names, or None for the lead and strangers."""
        return self.by_call.get(actor)

    @property
    def launches(self):
        """How many different helpers ran. A failed one counts, and picking one up again adds nothing."""
        return sum(helper.started for helper in self.helpers)

    def peak(self):
        """The most helpers at once. One without an end is still there, and one that was picked up again was kept."""
        marks = []
        for helper in self.helpers:
            if helper.started:
                marks += [(helper.first, 1)] + ([(helper.last, -1)] if helper.last is not None else [])
        most = now = 0
        for _place, change in sorted(marks):
            now += change
            most = max(most, now)
        return most

    def doubts(self):
        """Everything that keeps this record from being taken at its word."""
        return [*self.problems, *(problem for helper in self.helpers for problem in helper.problems)]
