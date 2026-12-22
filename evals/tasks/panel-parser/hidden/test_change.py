import unittest

from durations import minutes


class DurationTest(unittest.TestCase):
    def test_minutes(self):
        self.assertEqual(minutes("45m"), 45)

    def test_hours(self):
        self.assertEqual(minutes("2h"), 120)
        self.assertEqual(minutes("1h30m"), 90)

    def test_missing_unit(self):
        with self.assertRaises(ValueError):
            minutes("1h30")
