import unittest

from lockers import Lockers


class ResultsOnly(unittest.TestCase):
    def test_choice_and_reuse(self):
        opened, entries = [], []
        lockers = Lockers({4: 5, 1: 5, 2: 3}, lambda *entry: entries.append(entry), opened.append)
        self.assertEqual([lockers.drop(name, 3) for name in "abc"], [2, 1, 4])
        self.assertEqual(lockers.collect("b"), 1)
        self.assertEqual(opened, [2, 1, 4, 1])
        self.assertEqual(len(entries), 4)
