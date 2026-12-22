import unittest

from ledger import Ledger


class ReadsInternals(unittest.TestCase):
    def test_private_state(self):
        ledger = Ledger({"ana": 10})
        ledger.charge("ana", "r1", 4)
        self.assertEqual(ledger._charges, {("ana", "r1"): (4, 6)})
