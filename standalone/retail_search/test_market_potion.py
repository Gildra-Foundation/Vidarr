import csv
from pathlib import Path
from unittest import TestCase
from .market_potion import calibration


class PotionTests(TestCase):
    def setUp(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "docs/gildra-engine/market-controls-m61.csv"
        )
        with path.open() as f:
            self.rows = list(csv.DictReader(f))

    def test_purchase_outcomes_never_calibrate_potion(self):
        line = calibration(self.rows)
        self.assertAlmostEqual(float(line.split()[-1]), 1.1922949414)
        self.assertEqual(
            line,
            calibration([r for r in self.rows if not r["trial"].startswith("pair")]),
        )

    def test_reject_invalid_controls(self):
        for key, value in [
            ("crit", "247"),
            ("potion_of_recklessness_Crit", "25"),
            ("seed", "12"),
            ("dps", "nan"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                calibration(
                    [
                        dict(r, **{key: value}) if r["trial"] == "tie" else r
                        for r in self.rows
                    ]
                )
