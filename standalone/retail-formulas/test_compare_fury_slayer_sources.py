import csv
import io
from math import isclose, isfinite
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import compare_fury_slayer_sources as audit
import measure_fury_slayer_horizon as horizon


class SlayerSources(unittest.TestCase):
    def test_components_and_totals_on_the_same_six_controls(self):
        with redirect_stdout(io.StringIO()):
            comparisons = audit.check(audit.SOURCES)
        self.assertEqual(list(comparisons), list(audit.MODES))
        before, _, _, _ = comparisons["predictions"]
        after, peak, change, wins = comparisons["distributed"]
        self.assertLess(after, before)
        self.assertLess(peak, 1.0)
        self.assertLess(change, 0.2)
        self.assertEqual(wins, 3)

    def test_component_counted_twice_or_weapon_stats_changed(self):
        key = "plate", 1, 1
        b = audit.rows(audit.REPORT / "plate.csv")[key]
        x = audit.rows(audit.SOURCES / "async.csv")[key]
        for k, delta, reason in [
            ("rb", x["rb"], "dps"),
            ("odyn_mh", 1.0, "odyn_dps"),
            ("crit", 1.0, "crit"),
        ]:
            with self.assertRaisesRegex(ValueError, reason):
                audit.validate({**x, k: x[k] + delta}, b, key)

    def test_changed_frozen_breakdown_is_rejected(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            (folder / "predictions.csv").write_bytes(
                (audit.SOURCES / "predictions.csv").read_bytes() + b"\n"
            )
            with self.assertRaisesRegex(ValueError, "predictions"):
                audit.check(folder)

    def test_near_tie_measurements_use_complete_paired_controls(self):
        for file, modes in [
            (
                "sensitivity",
                "ideal queue response async lag4 lag6 poll90 poll110 aura25 aura35",
            ),
            ("poll", "mean distributed distributed4 distributed6"),
        ]:
            with (audit.SOURCES / f"{file}.csv").open(newline="") as stream:
                records = list(csv.DictReader(stream))
            expected = [(index, t) for index in (1, 2) for t in modes.split()]
            for (index, t), r in zip(expected, records, strict=True):
                self.assertEqual(
                    (r.pop("profile"), r.pop("timing")), (f"MID{index}", t)
                )
                x = {k: float(v) for k, v in r.items()}
                self.assertEqual(
                    (x["seed"], x["groups"], x["seconds"]), (501071 + index, 8192, 120)
                )
                self.assertTrue(
                    all(
                        isfinite(v) and (k == "gain_pct" or v > 0) for k, v in x.items()
                    )
                )
                self.assertTrue(
                    isclose(x["gain_pct"], 100 * (x["without_pair"] / x["base"] - 1))
                )

    def test_retry_distribution_raises_only_the_short_exact_cap(self):
        ideal = horizon.cases(haste=True)
        distributed = horizon.cases(haste=True, distributed=True)
        for a, b in zip(ideal, distributed, strict=True):
            if a.series == "exact":
                self.assertGreater(b.budget, a.budget)
                self.assertEqual(b._replace(budget=a.budget), a)
            else:
                self.assertEqual(a, b)
