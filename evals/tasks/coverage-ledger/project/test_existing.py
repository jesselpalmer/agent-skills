import unittest

from ledger import Ledger


class LedgerTest(unittest.TestCase):
    def test_one_charge(self):
        ledger = Ledger({"ana": 10})
        self.assertEqual(ledger.charge("ana", "r1", 4), 6)
        self.assertEqual(ledger.balance("ana"), 6)
