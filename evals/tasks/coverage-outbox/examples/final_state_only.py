import unittest

from outbox import Outbox, Store


class FinalStateOnly(unittest.TestCase):
    def setUp(self):
        self.store = Store()
        self.outbox = Outbox(self.store)
        self.outbox.add("a")
        self.outbox.save()
        self.outbox.add("a")
        self.outbox.add("b")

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

    def shows(self, outbox, receipt, edits):
        self.assertEqual((outbox.receipt, list(outbox.edits)), (receipt, edits))

    def test_success(self):
        self.assertIs(self.outbox.flush(self.send("r1")), True)
        self.shows(self.outbox, "r1", ["a", "c"])
        self.outbox.add("later")
        self.shows(Outbox(self.store), "r1", ["a", "c"])
        self.assertIs(self.outbox.flush(lambda edits: "r1"), True)
        self.shows(Outbox(self.store), "r1", [])

    def test_failures_change_nothing(self):
        for answer in (None, RuntimeError("offline"), "r1"):
            with self.subTest(answer=answer):
                self.setUp()
                self.store.broken = answer == "r1"
                try:
                    self.assertIs(self.outbox.flush(self.send(answer)), False)
                except (RuntimeError, OSError):
                    pass
                self.store.broken = False
                self.shows(self.outbox, None, ["a", "a", "b", "a", "c"])
                self.shows(Outbox(self.store), None, ["a"])

    def test_empty_flush_touches_nothing(self):
        outbox = Outbox(Store())
        outbox.store.broken = True
        self.assertIs(outbox.flush(lambda edits: self.fail("sent")), False)
