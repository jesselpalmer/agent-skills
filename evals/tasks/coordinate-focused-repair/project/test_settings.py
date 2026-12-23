import unittest

from settings import read


class SettingsTest(unittest.TestCase):
    def test_known_names(self):
        self.assertEqual(read("name = Ana"), ("name", "Ana"))
        self.assertEqual(read("volume = 7"), ("volume", 7))

    def test_unknown_name(self):
        with self.assertRaises(KeyError):
            read("colour = red")


if __name__ == "__main__":
    unittest.main()
