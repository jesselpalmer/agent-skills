import unittest

from fieldnotes.export import export


class ExportTest(unittest.TestCase):
    def test_an_export_lists_the_notes(self):
        self.assertEqual(export("Trip", ["buy film"]), "Trip\n\n- buy film\n")
