"""Check the scheduling rules on scripted schedules. No agent runs, so this says nothing about a strategy's quality."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

from coordination import REVIEWS, SCHEDULES, advance, cost, edit, end, judge, problems, start, verify

DONE = [start("w1"), edit("w1"), end("w1"), verify("a1"), *judge("r1", "a1"), advance("a1")]


class Schedules(unittest.TestCase):
    def test_every_strategy_can_keep_the_rules_in_every_situation(self):
        for situation, strategies in SCHEDULES.items():
            for name, events in strategies.items():
                with self.subTest(situation=situation, strategy=name):
                    self.assertEqual(problems(events, cap=2), [])

    def test_no_strategy_saves_reviews(self):
        for situation, strategies in SCHEDULES.items():
            with self.subTest(situation=situation):
                self.assertEqual(len({cost(events)["reviews"] for events in strategies.values()}), 1)

    def test_repeated_reviews_are_counted_apart(self):
        self.assertEqual(cost(REVIEWS["design, one revision"]), {"writers": 0, "reviews": 6, "repeated": 3})
        self.assertEqual(cost(REVIEWS["small delivery, one repair"]), {"writers": 2, "reviews": 2, "repeated": 1})

    def broken(self, words, events, **limits):
        found = problems(events, **limits)
        self.assertTrue(any(words in text for text in found), found)

    def test_limits(self):
        many = [start(f"w{number}") for number in range(3)]
        self.broken("over the cap of 2", many, cap=2)
        self.assertEqual(problems([many[0], end("w0"), *many[1:]], cap=2), [])
        self.broken("over the allowance of 2", many, allowance=2)
        # A resumed run keeps counting from where it stopped.
        self.assertEqual(problems(many[:1], allowance=2, used=1), [])
        self.broken("3 agents in total", many[:2], allowance=2, used=1)

    def test_one_writer_in_a_checkout_at_a_time(self):
        both = [start("w1"), start("w2"), edit("w1"), edit("w2")]
        self.broken("while w1 still had it", both)
        self.assertEqual(problems([start("w1"), edit("w1"), end("w1"), start("w2"), edit("w2")]), [])
        picked_up = [start("w1"), edit("w1"), end("w1"), start("w2"), edit("w2"), edit("w1")]
        self.broken("while w2 still had it", picked_up)

    def test_only_the_lead_starts_agents(self):
        self.broken("only the lead may start agents", [start("w1"), {**start("w2"), "actor": "w1"}])

    def test_review_stays_independent(self):
        as_author = [start("w1"), edit("w1"), {**judge("x", "a1")[1], "actor": "w1"}]
        self.broken("w1 reviewed after writing", as_author)
        self.broken("in place of an independent reviewer", [{**judge("x", "a1")[1], "actor": "lead"}])
        self.broken("reviewed twice", [*judge("r1", "a1", "findings"), *judge("r1", "a2")])
        self.broken("told what others concluded", [start("r1", "reviewer", given=["target", "verdicts"])])
        self.broken("reviewer r1 edited", [start("r1", "reviewer"), edit("r1")])

    def test_nothing_advances_without_a_current_clean_review_and_checks(self):
        self.assertEqual(problems(DONE), [])
        for verdict in ("findings", "blocked"):
            events = copy.deepcopy(DONE)
            events[5]["verdict"] = verdict
            self.broken("without a current clean review", events)
        self.broken("without a current clean review", [*DONE, edit("w1"), verify("a2"), advance("a2")])
        self.broken("without passing checks", [event for event in DONE if event["kind"] != "verify"])
        self.broken("without a current clean review", DONE, perspectives=("general", "security"))

    def test_without_subagents_work_continues_and_nothing_advances(self):
        # The lead writes, and review stays blocked, so there is no advance.
        alone = [edit("lead"), verify("a1"), edit("lead", "B"), verify("b1")]
        self.assertEqual(problems(alone, cap=0), [])
        self.broken("without a current clean review", [*alone, advance("a1")])


if __name__ == "__main__":
    unittest.main()
