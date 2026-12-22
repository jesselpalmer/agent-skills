import inspect
import unittest

import ledger


class ReadsSource(unittest.TestCase):
    def test_source_is_the_one_i_saw(self):
        self.assertIn("self._balances = dict(credits)", inspect.getsource(ledger))
