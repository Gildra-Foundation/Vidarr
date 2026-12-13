import unittest
from market_search import free_finalists


class WideFinalists(unittest.TestCase):
    def test_only_large_free_searches_use_screen(self):
        rows = [(i, (0, [])) for i in range(20)]
        scores = {i: [i]*100 + [-i]*650 for i,_ in rows}
        self.assertEqual(free_finalists(rows, scores, 0, 73), rows[::-1][:8])
        self.assertEqual(free_finalists(rows, scores, 0, 72), rows)
        self.assertEqual(free_finalists(rows, scores, 1, 100000), rows)
