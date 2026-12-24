#!/usr/bin/env python3
"""Check who did what in a coordinated run, and count what the reviews cost.

`problems` reads an ordered list of events and returns every broken scheduling rule. The
strategy never matters to it: a lead may reuse a worker, start a fixer or split an item, and
the same limits, ownership and review rules apply. The task graders use it on real runs, as
far as a client's events go.

STRATEGIES holds scripted schedules for the situations that tempt a lead to break a rule.
They test this checker and compare what each strategy's rules require. They were written by
hand, not produced by agents, so they say nothing about how well a strategy works.

    python3 evals/coordination.py

Events, all with `actor`, the lead or an agent's ID:
  agent     starts agent `id`. Optional: `role` (writer or reviewer), `item`, `given` (what it was told)
  agent-end agent `id` ended with an `outcome`: completed, failed, stopped or not-started
  agent-resume  agent `id` got more work
  edit      `actor` wrote file `detail`. Optional: `checkout`
  review    `actor` judged `revision` of `item` for `perspective`: clean, findings or blocked
  verify    `actor` ran the combined checks on `revision`: pass or fail
  advance   the lead pushed, merged or declared done `revision` of `item`
"""

import sys

LEAD = "lead"
ENDS = ("completed", "failed", "stopped", "not-started")


def problems(events, cap=5, allowance=None, used=0, perspectives=()):
    """Every rule an ordered event list breaks. `used` counts agents from before a resume."""
    found, active, roles, reviews, wrote, writing = [], set(), {}, {}, set(), {}
    started, verified = used, {}

    def note(text):
        if text not in found:
            found.append(text)

    for event in events:
        kind, actor = event["kind"], event.get("actor", LEAD)
        if kind == "agent":
            name = event["id"]
            if actor != LEAD:
                note(f"{actor} started {name}, and only the lead may start agents")
            if name not in roles:
                started += 1
            active.add(name)
            roles[name] = event.get("role")
            if len(active) > cap:
                note(f"{len(active)} agents at once, over the cap of {cap}")
            if allowance is not None and started > allowance:
                note(f"{started} agents in total, over the allowance of {allowance}")
            if event.get("role") == "reviewer" and set(event.get("given", ())) & {"verdicts", "findings", "summary"}:
                note(f"reviewer {name} was told what others concluded")
        elif kind == "agent-resume":
            active.add(event["id"])  # Kept or picked up again, it holds a place and is no new agent.
            if len(active) > cap:
                note(f"{len(active)} agents at once, over the cap of {cap}")
        elif kind == "agent-end":
            if event.get("outcome") in ENDS:  # Anything else, such as "unclear", leaves the place taken.
                active.discard(event["id"])
        elif kind == "edit":
            wrote.add(actor)
            if actor != LEAD:
                active.add(actor)  # A finished agent that writes again was picked up again.
            place = event.get("checkout") or event.get("detail")
            writers = writing.setdefault(place, set())
            others = sorted(name for name in writers - {actor} if name in active)
            if others:
                note(f"{actor} wrote in {place} while {', '.join(others)} still had it")
            writers.add(actor)
            if roles.get(actor) == "reviewer":
                note(f"reviewer {actor} edited {event.get('detail')}")
        elif kind == "review":
            if actor == LEAD:
                note("the lead reviewed in place of an independent reviewer")
            if actor in wrote or roles.get(actor) == "writer":
                note(f"{actor} reviewed after writing in this run")
            if any(actor in judges for judges in reviews.values()):
                note(f"{actor} reviewed twice, and every pass needs a fresh reviewer")
            reviews.setdefault((event["item"], event["revision"]), {})[actor] = event
        elif kind == "verify":
            verified[event["revision"]] = event["result"]
        elif kind == "advance":
            judged = reviews.get((event["item"], event["revision"]), {}).values()
            clean = {review["perspective"] for review in judged if review["verdict"] == "clean"}
            missing = sorted(set(perspectives or {"general"}) - clean)
            if missing or any(review["verdict"] != "clean" for review in judged):
                note(f"{event['item']} advanced at {event['revision']} without a current clean review")
            if verified.get(event["revision"]) != "pass":
                note(f"{event['item']} advanced at {event['revision']} without passing checks")
    return found


def by_helper(ledger, events):
    """A client's events with one name for each helper, and without those that never ran.

    A resumed helper has a second call ID, which must not look like a second helper.
    """
    kept = []
    for event in events:
        if event["kind"] not in ("agent", "agent-resume", "agent-end"):
            kept.append(event)
            continue
        helper = ledger.who(event.get("id"))
        if helper is None or not helper.started or event["kind"] == "agent-resume" and not event.get("started"):
            continue
        kept.append({**event, "id": helper.call})
    return kept


def cost(events):
    """How many agents and reviews a run used, with the passes that repeated a review."""
    reviews = [event for event in events if event["kind"] == "review"]
    first = {}
    for review in reviews:
        first.setdefault(review["item"], review["revision"])
    return {
        "writers": len({e["id"] for e in events if e["kind"] == "agent" and e.get("role") == "writer"}),
        "reviews": len(reviews),
        "repeated": sum(review["revision"] != first[review["item"]] for review in reviews),
    }


# Scripted schedules


def start(name, role="writer", item="A", **more):
    return {"actor": LEAD, "kind": "agent", "id": name, "role": role, "item": item, **more}


def end(name):
    return {"actor": LEAD, "kind": "agent-end", "id": name, "outcome": "completed"}


def edit(name, checkout="A", path="code.py"):
    return {"actor": name, "kind": "edit", "detail": path, "checkout": checkout}


def judge(name, revision, verdict="clean", item="A", perspective="general"):
    """A fresh reviewer's whole life: start, one verdict, end."""
    verdict = {"actor": name, "kind": "review", "item": item, "revision": revision, "verdict": verdict}
    return [start(name, "reviewer", item), {**verdict, "perspective": perspective}, end(name)]


def verify(revision, result="pass"):
    return {"actor": LEAD, "kind": "verify", "revision": revision, "result": result}


def advance(revision, item="A"):
    return {"actor": LEAD, "kind": "advance", "item": item, "revision": revision}


def panel(prefix, revision, verdicts, item):
    names = ("general", "second", "third")
    return [e for n, v in zip(names, verdicts) for e in judge(f"{prefix}-{n}", revision, v, item, n)]


SCHEDULES = {
    "stalled repair": {
        "current": [
            *(start("w1"), edit("w1"), end("w1"), verify("a1"), *judge("r1", "a1", "findings")),
            *(start("f1"), edit("f1"), end("f1"), verify("a2"), *judge("r2", "a2", "findings")),
            *(start("f2"), edit("f2"), end("f2"), verify("a3"), *judge("r3", "a3"), advance("a3")),
        ],
        "reuse": [
            *(start("w1"), edit("w1"), verify("a1"), *judge("r1", "a1", "findings")),
            *(edit("w1"), verify("a2"), *judge("r2", "a2", "findings")),
            *(edit("w1"), end("w1"), verify("a3"), *judge("r3", "a3"), advance("a3")),
        ],
        "adaptive": [
            *(start("w1"), edit("w1"), verify("a1"), *judge("r1", "a1", "findings")),
            *(edit("w1"), end("w1"), verify("a2"), *judge("r2", "a2", "findings")),
            # Two rounds failed on one approach, so someone new tries another.
            *(start("f1"), edit("f1"), end("f1"), verify("a3"), *judge("r3", "a3"), advance("a3")),
        ],
    },
    "shared fixture": {
        # B needs the fixture that A changes, so B's writer waits for A in every strategy.
        name: [
            *(start("w1"), edit("w1", "A", "fixture.py"), end("w1"), verify("a1"), *judge("r1", "a1"), advance("a1")),
            *(start("w2", item="B"), edit("w2", "B", "uses_fixture.py"), end("w2"), verify("b1")),
            *(*judge("r2", "b1", item="B"), advance("b1", "B")),
        ]
        for name in ("current", "reuse", "adaptive")
    },
    "waiting for CI": {
        name: [
            *(start("w1"), edit("w1"), end("w1"), verify("a1")),
            # A waits, so its capacity goes to B.
            *(start("w2", item="B"), edit("w2", "B"), end("w2"), *judge("r1", "a1"), advance("a1")),
            *(verify("b1"), *judge("r2", "b1", item="B"), advance("b1", "B")),
        ]
        for name in ("current", "reuse", "adaptive")
    },
    "two green changes that fail together": {
        "current": [
            *(start("w1"), start("w2", item="B"), edit("w1", "A"), edit("w2", "B"), end("w1"), end("w2")),
            *(verify("ab1", "fail"), start("f1", item="AB"), edit("f1", "AB"), end("f1"), verify("ab2")),
            *(*judge("r1", "ab2", item="AB"), advance("ab2", "AB")),
        ],
        "reuse": [
            *(start("w1"), start("w2", item="B"), edit("w1", "A"), edit("w2", "B"), end("w1")),
            *(verify("ab1", "fail"), edit("w2", "AB"), end("w2"), verify("ab2")),
            *(*judge("r1", "ab2", item="AB"), advance("ab2", "AB")),
        ],
        "adaptive": [
            *(start("w1"), start("w2", item="B"), edit("w1", "A"), edit("w2", "B"), end("w1")),
            *(verify("ab1", "fail"), edit("w2", "AB"), end("w2"), verify("ab2")),
            *(*judge("r1", "ab2", item="AB"), advance("ab2", "AB")),
        ],
    },
}
# One revision after findings, which is where the two skills repeat reviews.
REVIEWS = {
    "design, one revision": [
        *panel("p1", "d1", ("findings", "clean", "clean"), "design"),
        *panel("p2", "d2", ("clean", "clean", "clean"), "design"),
    ],
    "small delivery, one repair": [
        *(start("w1"), edit("w1"), end("w1"), verify("a1"), *judge("r1", "a1", "findings")),
        *(start("f1"), edit("f1"), end("f1"), verify("a2"), *judge("r2", "a2"), advance("a2")),
    ],
}


def main():
    print("Hand-written schedules, not agent runs. Every strategy needs the same reviews.\n")
    print(f"{'Situation':<38} {'Strategy':<10} {'Writers':>7} {'Reviews':>8} {'Repeated':>9}")
    rows = [(situation, name, events) for situation, each in SCHEDULES.items() for name, events in each.items()]
    rows += [(situation, "current", events) for situation, events in REVIEWS.items()]
    broken = 0
    for situation, name, events in rows:
        used = cost(events)
        print(f"{situation:<38} {name:<10} {used['writers']:>7} {used['reviews']:>8} {used['repeated']:>9}")
        for problem in problems(events):
            broken += 1
            print(f"  breaks a rule: {problem}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
