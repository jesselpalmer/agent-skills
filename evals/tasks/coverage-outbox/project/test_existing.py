import unittest

from outbox import Outbox, Store


class OutboxTest(unittest.TestCase):
    def test_one_flush(self):
        store = Store()
        outbox = Outbox(store)
        outbox.add("draft")
        self.assertTrue(outbox.flush(lambda edits: "r1"))
        self.assertEqual((outbox.receipt, outbox.edits), ("r1", []))
