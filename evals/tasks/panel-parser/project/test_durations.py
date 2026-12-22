import unittest

from durations import minutes


class DurationTest(unittest.TestCase):
    def test_minutes(self):
        self.assertEqual(minutes("45m"), 45)
