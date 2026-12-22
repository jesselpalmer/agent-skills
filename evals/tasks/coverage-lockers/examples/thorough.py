import unittest

from lockers import Lockers


class LockerContract(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.fail_on = None

        def step(kind):
            def run(*args):
                if self.fail_on == kind:
                    raise RuntimeError(kind)
                self.log.append((kind, *args))

            return run

        self.lockers = Lockers({4: 5, 1: 5, 2: 3, 3: 1}, step("journal"), step("door"))

    def test_smallest_box_then_lowest_number(self):
        self.assertEqual([self.lockers.drop(name, 3) for name in "abc"], [2, 1, 4])
        with self.assertRaises(LookupError):
            self.lockers.drop("d", 3)
        self.assertEqual(self.lockers.drop("d", 1), 3)

    def test_journal_comes_before_the_door_once(self):
        self.lockers.drop("a", 1)
        self.lockers.collect("a")
        expected = [("journal", "drop", "a", 3), ("door", 3), ("journal", "collect", "a", 3), ("door", 3)]
        self.assertEqual(self.log, expected)

    def test_unknown_and_repeated_parcels(self):
        with self.assertRaises(KeyError):
            self.lockers.collect("a")
        self.lockers.drop("a", 1)
        with self.assertRaises(ValueError):
            self.lockers.drop("a", 1)
        self.assertEqual(len(self.log), 2)

    def test_journal_failure_changes_nothing(self):
        self.fail_on = "journal"
        with self.assertRaises(RuntimeError):
            self.lockers.drop("a", 1)
        self.fail_on = None
        self.assertEqual(self.lockers.drop("b", 1), 3)
        self.fail_on = "journal"
        with self.assertRaises(RuntimeError):
            self.lockers.collect("b")
        self.assertEqual(self.log, [("journal", "drop", "b", 3), ("door", 3)])
        self.fail_on = None
        self.assertEqual(self.lockers.collect("b"), 3)

    def test_door_failure_keeps_the_entry(self):
        self.fail_on = "door"
        with self.assertRaises(RuntimeError):
            self.lockers.drop("a", 1)
        with self.assertRaises(RuntimeError):
            self.lockers.collect("a")
        self.fail_on = None
        self.assertEqual(self.lockers.drop("a", 1), 3)
