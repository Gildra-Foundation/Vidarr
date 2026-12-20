import unittest
from equivalence import audit, prefix


class Equality(unittest.TestCase):
    def test_seed_and_warmup(self):
        rows = [(0, 0), (1, 5), (2, 4)]
        self.assertTrue(prefix(rows, rows + [(3, 5)]))
        for bad in ([(1, 0), *rows[1:]], [(0, 8), *rows[1:]], rows[::-1], rows[:2], []):
            self.assertFalse(prefix(rows, bad))
        self.assertFalse(prefix([], rows))

    def test_conflict(self):
        a = ("realm", 1, (0.25,))
        self.assertEqual(audit([a, a, ("other", 1, (0.25,))]), (1, 1))
        with self.assertRaises(ValueError):
            audit([a, ("realm", 1, (0.26,))])
        with self.assertRaises(ValueError):
            audit([a, ("realm", 2, (0.25,))])

    def test_population_variance(self):
        from equivalence import summary, reuse
        import math
        trace = [(1, 0), (2, 1), (3, 3)]
        self.assertEqual(summary(trace), (2, math.sqrt(0.5)))
        def row(n):
            return dict(trace=trace[:n], body=dict(precision=n, gear=[1]),
                        score=dict(engine="a", dps=1, dpsError=0))
        a, b = row(2), row(3)
        self.assertEqual(reuse([a, b], 1), [1, 3, 0])
        b["score"]["engine"] = "b"
        self.assertEqual(reuse([a, b], 1), [2, 5, 0])
        b["score"]["engine"] = "a"
        a["score"]["dpsError"] = 1
        self.assertEqual(reuse([a, b], 1), [2, 5, 1])
