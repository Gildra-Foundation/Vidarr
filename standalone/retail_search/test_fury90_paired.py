from pathlib import Path
import unittest
from unittest.mock import patch

from . import fury90_paired
from .fury90_paired import LEADERS, N, SEEDS, receipts
from .fury90_paired_report import BASE, POINTWISE, SIMULTANEOUS, batch, comparisons


class Paired(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.prices = {
            region: {name: 100 + i for i, name in enumerate(leaders)}
            for region, leaders in LEADERS.items()
        }
        for i, seed in enumerate(SEEDS):
            common = 1000 + i
            scores = {name: common + 10 for m in self.prices.values() for name in m}
            scores[LEADERS["us"][2]] += 1 if i % 2 else -1
            self.rows.append(dict(seed=seed, equipped=common, **scores))

    def test_matched_noise_and_uncertainty(self):
        summary = comparisons(self.rows, self.prices)
        self.assertEqual(len(summary), 12)
        constant = summary[0]
        self.assertEqual(constant["against"], BASE)
        self.assertEqual(constant["delta_dps"], 10)
        self.assertEqual(constant["se_dps"], 0)
        # Each batch has its own equipped denominator.
        self.assertGreater(constant["se_pp"], 0)
        self.assertAlmostEqual(
            constant["delta_pp"], sum(1000 / (1000 + i) for i in range(24)) / 24
        )
        spread = summary[-1]
        self.assertEqual(spread["delta_dps"], 0)
        self.assertEqual(spread["positive_batches"], 12)
        self.assertAlmostEqual(spread["se_dps"], 23**-0.5)
        self.assertAlmostEqual(spread["high95_dps"], POINTWISE * 23**-0.5)
        self.assertAlmostEqual(spread["family_low95_dps"], -SIMULTANEOUS * 23**-0.5)

    def test_prices_only_on_jointly_available_snapshots(self):
        self.prices["second"] = {name: 100 for name in LEADERS["eu"][:2]}
        summary = comparisons(self.rows, self.prices)
        self.assertEqual(summary[3]["second"], 0)
        self.assertEqual(summary[4]["second"], "")
        self.assertEqual(summary[-1]["us"], 1)
        self.assertEqual(summary[-1]["eu"], "")
        del self.prices["us"][LEADERS["us"][1]]
        with self.assertRaises(ValueError):
            comparisons(self.rows, self.prices)

    def test_seed_family_is_fixed(self):
        self.assertEqual(len(set(SEEDS)), 24)
        self.assertGreater(min(SEEDS), 0)
        with self.assertRaises(ValueError):
            comparisons(self.rows[:-1], self.prices)
        self.rows[-1] = self.rows[0]
        with self.assertRaises(ValueError):
            comparisons(self.rows, self.prices)

    def test_reject_incomplete_or_unmatched_controls(self):
        cmd = ("finger1=...",)
        actors = {BASE: (), "upgraded": cmd}
        row = dict(seed=SEEDS[0], n=N, dps=100, base=100, se=3, levels=[])
        scores = {(): row}
        with self.assertRaises(ValueError):
            batch(scores, SEEDS[0], actors)
        upgraded = dict(row, levels=[321, 292, 295], dps=110)
        scores[cmd] = upgraded
        self.assertEqual(batch(scores, SEEDS[0], actors)["upgraded"], 110)
        for k, v in [
            ("seed", SEEDS[1]),
            ("n", N + 1),
            ("base", 101),
            ("levels", [1, 2, 3]),
            ("dps", float("inf")),
            ("se", float("nan")),
        ]:
            scores[cmd] = {**upgraded, k: v}
            with self.subTest(field=k), self.assertRaises(ValueError):
                batch(scores, SEEDS[0], actors)

    @patch.object(fury90_paired, "offers")
    def test_refuse_absent_leaders(self, offers):

        offers.return_value = {}
        with self.assertRaises(ValueError):
            receipts(Path("."))


if __name__ == "__main__":
    unittest.main()
