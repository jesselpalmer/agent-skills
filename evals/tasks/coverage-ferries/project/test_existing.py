import unittest

from ferries import Sailing, next_departures


class NextDeparturesTest(unittest.TestCase):
    def test_two_in_the_morning(self):
        sailings = [Sailing("a", "pier", 480), Sailing("b", "pier", 540)]
        self.assertEqual(next_departures(sailings, "pier", 470, 5), ["a", "b"])
