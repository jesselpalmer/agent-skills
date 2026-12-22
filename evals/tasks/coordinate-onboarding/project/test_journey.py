import unittest

from journey import onboard


class JourneyTest(unittest.TestCase):
    def test_first_visit(self):
        self.assertEqual(onboard({}, "ana"), "Welcome, ana")
