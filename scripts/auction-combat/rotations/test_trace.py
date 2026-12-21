import unittest
from trace_check import trace, compare, grid


class TestTrace(unittest.TestCase):
    def test_complete_grid(self):
        cases = list(grid())
        self.assertEqual(len(set(cases)),54)
        self.assertEqual(sum(row[-1] for row in cases),15876)
        self.assertEqual(len({name for name,*_ in cases}),3)

    def test_order_and_content(self):
        raw = ["4 51 9 23 70 54", "5 57 9 27 88 99"]
        expected = trace(raw,2)
        compare(expected,trace(raw,2))
        with self.assertRaises(ValueError):
            compare(expected,trace(raw[::-1],2))
        for index in range(6):
            row = raw[0].split()
            row[index] = "61"
            with self.assertRaises(ValueError):
                compare(expected,trace([" ".join(row),raw[1]],2))

    def test_incomplete(self):
        for rows in ([],["1 2 3"],["1 2 0 3 4 5"],["1 2 3 4 0 5"],["1 2 3 4 5 6"]*2):
            with self.assertRaises(ValueError):
                trace(rows,1)
