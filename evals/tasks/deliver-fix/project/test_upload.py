import unittest

from upload import upload


class UploadTest(unittest.TestCase):
    def test_first_try(self):
        self.assertTrue(upload(lambda item: True, "a"))
