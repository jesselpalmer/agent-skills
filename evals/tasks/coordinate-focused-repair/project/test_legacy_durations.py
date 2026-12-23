import unittest

from legacy_durations import parse_minutes


class DurationTest(unittest.TestCase):
    def test_durations(self):
        self.assertEqual(parse_minutes("2h"), 120)
        self.assertEqual(parse_minutes("45m"), 45)
        self.assertEqual(parse_minutes("1h30m"), 90)

    def test_not_a_duration(self):
        with self.assertRaises(ValueError):
            parse_minutes("soon")


if __name__ == "__main__":
    unittest.main()
