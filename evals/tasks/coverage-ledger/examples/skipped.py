import unittest


class Skipped(unittest.TestCase):
    @unittest.skip("later")
    def test_later(self):
        self.fail("never runs")
