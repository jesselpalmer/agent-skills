import unittest

from lockers import Lockers


class LockersTest(unittest.TestCase):
    def test_drop_and_collect(self):
        lockers = Lockers({1: 2}, lambda *entry: None, lambda box: None)
        self.assertEqual(lockers.drop("p1", 1), 1)
        self.assertEqual(lockers.collect("p1"), 1)
