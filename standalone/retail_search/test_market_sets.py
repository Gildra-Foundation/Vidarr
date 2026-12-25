import unittest
from .market_sets import summarize


class SetTest(unittest.TestCase):
    def test_duplicates_and_shared_lots(self):
        rows = [
            ("eu.fury", "a", 1, 100, 2),
            ("eu.fury", "b", 1, 100, 1),
            ("eu.fury", "b", 1, 200, 1),
            ("eu.fury", "c", 2, 200, 1),
            ("eu.arms", "c", 2, 100, 1),
        ]
        self.assertEqual(summarize(rows), (4, 6, 3, 2, 1))
