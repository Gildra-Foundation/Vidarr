import csv
from pathlib import Path
from unittest import TestCase

from .fury_sky_reference import verify

DOCS = Path(__file__).resolve().parents[2] / "docs/gildra-engine"


class SkyfuryReference(TestCase):
    def setUp(self):
        with (DOCS / "fury-passive-simc-m73.csv").open() as f:
            self.baseline = {
                r["mode"]: r for r in csv.DictReader(f) if r["case"] == "base"
            }
        with (DOCS / "fury-sky-simc-m74.csv").open() as f:
            self.rows = [
                {
                    key: value if key in ("mode", "sky", "seed", "n") else float(value)
                    for key, value in row.items()
                }
                for row in csv.DictReader(f)
            ]

    def test_isolated_effects_reproduce_reference(self):
        verify(self.rows, self.baseline)
        for row in self.rows:
            for hand in ("mh", "oh"):
                procs = row[hand + "_procs"]
                self.assertEqual(procs > 0, row["sky"] in ("proc", "both"))
                self.assertGreater(row[hand + "_swings"], procs)

    def test_incomplete_or_reassigned_samples(self):
        with self.assertRaises(ValueError):
            verify(self.rows[:-1] + [self.rows[0]], self.baseline)
        for field in ("mastery_rating", "mastery_pct", "mh_swings", "oh_procs"):
            altered = [dict(r) for r in self.rows]
            next(r for r in altered if r["sky"] == "mastery")[field] += 1
            with self.assertRaises(ValueError):
                verify(altered, self.baseline)
