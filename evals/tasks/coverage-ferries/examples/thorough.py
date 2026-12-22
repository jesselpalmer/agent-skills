import copy
import unittest

from ferries import Sailing, next_departures


class DepartureBoard(unittest.TestCase):
    def test_filters_come_before_the_limit(self):
        sailings = [Sailing("x", "dock", 600), Sailing("y", "pier", 601, 0, True), Sailing("z", "pier", 602)]
        self.assertEqual(next_departures(sailings, "pier", 600, 1), ["z"])

    def test_due_now_is_first_and_earlier_ones_wrap(self):
        sailings = [Sailing("past", "pier", 599), Sailing("now", "pier", 600), Sailing("soon", "pier", 601)]
        self.assertEqual(next_departures(sailings, "pier", 600, 5), ["now", "soon", "past"])

    def test_delay_carries_past_midnight(self):
        sailings = [Sailing("late", "pier", 1430, 30), Sailing("early", "pier", 15)]
        self.assertEqual(next_departures(sailings, "pier", 5, 5), ["early", "late"])
        self.assertEqual(next_departures(sailings, "pier", 18, 5), ["late", "early"])

    def test_delay_changes_the_order(self):
        sailings = [Sailing("held", "pier", 610, 30), Sailing("prompt", "pier", 620)]
        self.assertEqual(next_departures(sailings, "pier", 600, 1), ["prompt"])

    def test_ties_and_limits(self):
        sailings = [Sailing("b", "pier", 700), Sailing("a", "pier", 690, 10), Sailing("c", "pier", 650)]
        self.assertEqual(next_departures(sailings, "pier", 600, 2), ["c", "a"])
        self.assertEqual(next_departures(sailings, "pier", 600, 0), [])

    def test_inputs_are_untouched(self):
        sailings = [Sailing("b", "pier", 700, 5), Sailing("a", "pier", 650, 5)]
        before = copy.deepcopy(sailings)
        next_departures(sailings, "pier", 600, 2)
        self.assertEqual(sailings, before)
