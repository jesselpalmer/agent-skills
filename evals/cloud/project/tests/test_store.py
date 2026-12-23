import tempfile
import unittest
from pathlib import Path

from fieldnotes.store import Store


class StoreTest(unittest.TestCase):
    def test_saved_notes_load_again(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "notes.json")
            store.save(["buy film"])
            self.assertEqual(store.load(), ["buy film"])
