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
            (1, 12, b"wrong_seed"),
            (2, 12, b"59011"),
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

    def test_change_only_triggers_a_second_round_when_the_new_lead_is_uncertain(self):
        for trial, seed, repeats in [
            (0, 59011, False),
            (1, 63110, False),
            (2, 63210, True),
        ]:
            data = (
                HYBRID / f"combined/runs/build1-{US}-combined-{trial}.tsv"
            ).read_bytes()
            pilot, checked = ranking(
                data, self.carts, US, seed, "combined", self.frozen
            )
            self.assertEqual(next(iter(pilot)), 187)
            self.assertEqual(pilot != checked, repeats)
            if repeats:
                with self.assertRaises(ValueError):
                    ranking(
                        b"\n".join(data.splitlines()[:13]),
                        self.carts,
                        US,
                        seed,
                        "combined",
                        self.frozen,
                    )
            else:
                with self.assertRaises(ValueError):
                    ranking(data, self.carts, US, seed, "paired", self.frozen)

    def test_overlapping_marginal_bands_keep_the_direct_pair_when_the_pick_leads(self):
        folder = HYBRID / "combined/runs"
        base = folder / f"build2-{US}-combined-0.tsv"
        forecast = HYBRID / "stream-market/runs" / filename("build2", US, "static", 1)
        pilot, final = ranking(
            base.read_bytes(), self.carts, US, 59021, "combined", forecast.read_bytes()
        )
        self.assertEqual(pilot, final)
        self.assertEqual(next(iter(pilot)), 187)
        self.assertEqual(pilot[194]["contender"], "1")
