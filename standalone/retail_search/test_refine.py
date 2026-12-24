from unittest import TestCase
from .refine import shortlist


def row(dps, se=1, n=100, seed=1):
    return dict(dps=dps, se=se, n=n, seed=seed)


class Refinement(TestCase):
    def test_strong_separation_skips_second_pass(self):
        for size in (1, 2, 5):
            self.assertEqual(
                shortlist({0: row(100), 1: row(50)}, self.fail, size),
                ([0, 1][:size], {}),
            )

    def test_uncertain_challenger_survives(self):
        def repeat(keys):
            self.assertEqual(keys, [0, 1, 3])
            return [row(x, 0.3, 1000, 2) for x in (100, 96, 98)]

        top, extra = shortlist(
            {0: row(100), 1: row(98), 2: row(90), 3: row(85, 8)}, repeat, 2
        )
        self.assertEqual(top, [0, 3])
        self.assertNotIn(2, extra)

    def test_invalid_refinement(self):
        for bad in [
            [],
            [row(1)] * 2,
            [row(1, n=101)] * 2,
            [row(1, seed=2)] * 2,
            [row(float("nan"), n=201, seed=2)] * 2,
        ]:
            with self.assertRaises(ValueError):
                shortlist({0: row(1), 1: row(1)}, lambda _: bad, 1)
