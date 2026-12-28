"""Exercise the small grid matrix offline with synthetic forecasts."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_thresholds as study
from test_measure_fury_cooldowns import forecasts, write


class ThresholdStudy(unittest.TestCase):
    def audit(self, change=None):
        with TemporaryDirectory() as work:
            folder = Path(work) / "test"
            external = {}

            def measure(args, path):
                health = 15 if "--execute" in args else 100
                grid = {"1": "One", "5": "Five", "thresholds": "Thresholds"}[args[1]]
                rows = []
                for row in forecasts(health):
                    branch = row["branch"]
                    if "--slayer-only" in args and branch != "slayer":
                        continue
                    self.assertIn("--bins=2", args)
                    self.assertIn("--cooldowns", args)
                    row.update(grid=grid, weapon_bins=2)
                    key = (
                        health,
                        row["profile"],
                        branch,
                        row["recklessness"],
                        row["avatar"],
                    )
                    external[key] = dict(
                        simc_dps=row["dps"], simc_rampage_per_s=row["rampage_per_s"]
                    )
                    rows.append(row)
                if change and path.name == "thresholds-15.csv":
                    change(rows)
                write(path, rows)
                return dict(
                    file=path.name,
                    seconds=1,
                    max_rss_kib=1,
                    sha256=sha256(path.read_bytes()).hexdigest(),
                )

            with patch.object(
                study.controls, "measure", side_effect=measure
            ), patch.object(study.controls, "audit", return_value=([], external)):
                study.run("rust", folder)
                return [cases for _, cases in study.audit(folder, "external")]

    def test_match_exact_profiles_only(self):
        cases = self.audit()
        self.assertEqual(list(map(len, cases)), [2, 2, 2, 8, 8])
        self.assertEqual(
            set(pair for batch in cases for pair in batch.values()), {(0.0, 0.0)}
        )

    def test_reject_incomplete_or_inconsistent_comparison(self):
        for change in (
            lambda batch: batch.pop(),
            lambda batch: batch[0].update(weapon_bins=1),
            lambda batch: batch[0].update(grid="One"),
            lambda batch: batch[0].update(residual=2e-12),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.audit(change)
