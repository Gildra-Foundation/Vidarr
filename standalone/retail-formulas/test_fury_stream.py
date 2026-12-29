"""Negative checks for archived selection, variance and refinement evidence."""

import unittest
from measure_fury_stream import HYBRID, US, eligible, ranking, filename, static_rows


class FrozenMarket(unittest.TestCase):
    def setUp(self):
        folder = HYBRID / "stream-market/runs"
        self.data = (folder / filename("build1", US, "paired", 8)).read_bytes()
        self.frozen = (folder / filename("build1", US, "static", 1)).read_bytes()
        self.carts = eligible(US)

    def verify(self, data):
        return ranking(data, self.carts, US, 59011, "paired", self.frozen)

    def test_refined_winner_was_in_the_original_purchases(self):
        self.assertEqual(static_rows(self.data), self.frozen)
        pilot, final = self.verify(self.data)
        self.assertEqual((next(iter(pilot)), next(iter(final))), (187, 187))
        self.assertEqual(set(pilot), set(final))

    def test_changed_cart_seed_cohort_and_comparison_are_rejected(self):
        for line, col, new in [
            (2, 2, b"187"),
            (3, 5, b"1"),
            (7, 4, b"0"),
            (7, 14, b"187"),
            (7, 15, b"0"),
            (8, 16, b"1"),
            (13, 12, b"59011"),
            (13, 13, b"4096"),
            (14, 2, b"187"),
        ]:
            with self.subTest(line=line, col=col):
                rows = self.data.splitlines()
                values = rows[line].split(b"\t")
                self.assertNotEqual(values[col], new)
                values[col] = new
                rows[line] = b"\t".join(values)
                with self.assertRaises(ValueError):
                    self.verify(b"\n".join(rows))
        with self.assertRaises(ValueError):
            self.verify(b"\n".join(self.data.splitlines()[:13]))
