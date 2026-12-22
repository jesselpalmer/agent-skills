import unittest


class AlwaysFails(unittest.TestCase):
    def test_nothing_is_ever_right(self):
        self.fail("caught it")
