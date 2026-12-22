import unittest

from outbox import Outbox, Store


class OutboxContract(unittest.TestCase):
    def setUp(self):
        self.store = Store()
        self.outbox = Outbox(self.store)
        self.outbox.add("a")
        self.outbox.save()
        self.outbox.add("a")
        self.outbox.add("b")
        self.real_write = self.store.write

    def shows(self, outbox, receipt, edits):
        self.assertEqual((outbox.receipt, list(outbox.edits)), (receipt, edits))

    def send(self, answer):
        def sender(edits):
            self.assertEqual(edits, ["a", "a", "b"])
            edits.clear()
            self.outbox.add("a")
            self.outbox.add("c")
            if isinstance(answer, Exception):
                raise answer
            return answer

        return sender

    def unchanged(self):
        self.shows(self.outbox, None, ["a", "a", "b", "a", "c"])
        self.shows(Outbox(self.store), None, ["a"])

    def test_commit_order_and_recovery(self):
        def watched(receipt, edits):
            self.unchanged()
            self.assertEqual((receipt, list(edits)), ("r1", ["a", "c"]))
            self.real_write(receipt, edits)

        self.store.write = watched
        self.assertIs(self.outbox.flush(self.send("r1")), True)
        self.shows(self.outbox, "r1", ["a", "c"])
        self.outbox.add("later")
        self.shows(Outbox(self.store), "r1", ["a", "c"])

    def test_decline_exception_and_failed_write_change_nothing(self):
        for answer in (None, RuntimeError("offline"), "r1"):
            with self.subTest(answer=answer):
                self.setUp()
                writes = []
                self.store.write = lambda *args, writes=writes: writes.append(args) or self.real_write(*args)
                self.store.broken = answer == "r1"
                if answer is None:
                    self.assertIs(self.outbox.flush(self.send(answer)), False)
                else:
                    with self.assertRaises((RuntimeError, OSError)):
                        self.outbox.flush(self.send(answer))
                self.assertEqual(len(writes), 1 if answer == "r1" else 0)
                self.store.broken = False
                self.unchanged()

    def test_retry_with_the_same_receipt(self):
        self.outbox.flush(lambda edits: "r1")
        self.outbox.add("d")
        self.assertIs(self.outbox.flush(lambda edits: "r1"), True)
        self.shows(Outbox(self.store), "r1", [])

    def test_empty_flush_touches_nothing(self):
        outbox = Outbox(Store())
        outbox.store.write = lambda *args: self.fail("wrote")
        self.assertIs(outbox.flush(lambda edits: self.fail("sent")), False)
