import unittest

from ledger import Ledger


class ChargeContract(unittest.TestCase):
    def test_retry_returns_the_first_receipt(self):
        ledger = Ledger({"ana": 10})
        self.assertEqual(ledger.charge("ana", "r1", 6), 4)
        self.assertEqual(ledger.charge("ana", "r2", 4), 0)
        self.assertEqual(ledger.charge("ana", "r1", 6), 4)
        self.assertEqual(ledger.balance("ana"), 0)

    def test_conflicting_fare_changes_nothing(self):
        ledger = Ledger({"ana": 10})
        ledger.charge("ana", "r1", 6)
        with self.assertRaises(ValueError):
            ledger.charge("ana", "r1", 5)
        self.assertEqual(ledger.balance("ana"), 4)
        self.assertEqual(ledger.charge("ana", "r1", 6), 4)

    def test_riders_are_separate(self):
        ledger = Ledger({"ana": 10, "ben": 8})
        ledger.charge("ana", "r1", 6)
        self.assertEqual(ledger.charge("ben", "r1", 3), 5)
        self.assertEqual(ledger.balance("ana"), 4)

    def test_decline_leaves_the_id_free(self):
        ledger = Ledger({"ana": 5})
        with self.assertRaises(ValueError):
            ledger.charge("ana", "r1", 6)
        self.assertEqual(ledger.balance("ana"), 5)
        self.assertEqual(ledger.charge("ana", "r1", 5), 0)

    def test_caller_keeps_its_mapping(self):
        credits = {"ana": 5}
        Ledger(credits).charge("ana", "r1", 2)
        self.assertEqual(credits, {"ana": 5})
