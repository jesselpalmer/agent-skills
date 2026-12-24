import unittest

from fieldnotes.sync import Sync


class SyncTest(unittest.TestCase):
    def test_a_flush_sends_everything_that_waits(self):
        sync, sent = Sync(), []
        sync.edit("one")
        sync.edit("two")
        self.assertEqual(sync.flush(sent.extend), 2)
        self.assertEqual((sent, sync.pending), (["one", "two"], []))
