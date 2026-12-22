import unittest

from ferries import Sailing, next_departures


class DaytimeOnly(unittest.TestCase):
    def test_terminal_cancelled_and_limit(self):
        sailings = [Sailing("x", "dock", 600), Sailing("y", "pier", 601, 0, True), Sailing("z", "pier", 602)]
        self.assertEqual(next_departures(sailings, "pier", 600, 1), ["z"])

    def test_due_now(self):
        self.assertEqual(next_departures([Sailing("a", "pier", 600)], "pier", 600, 1), ["a"])
