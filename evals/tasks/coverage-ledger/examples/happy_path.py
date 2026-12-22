import unittest

from ledger import Ledger


class HappyPath(unittest.TestCase):
    def test_two_charges(self):
        ledger = Ledger({"ana": 10})
        self.assertEqual(ledger.charge("ana", "r1", 3), 7)
        self.assertEqual(ledger.charge("ana", "r2", 3), 4)

    def test_retry_takes_nothing(self):
        ledger = Ledger({"ana": 10})
        ledger.charge("ana", "r1", 3)
        ledger.charge("ana", "r1", 3)
        self.assertEqual(ledger.balance("ana"), 7)
