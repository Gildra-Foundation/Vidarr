"""Known-answer and offline cross-checks for the gain decomposition."""

from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_fury_wounds_duration as duration
import check_fury_wounds_repeat as repeat
import check_fury_wounds_sources as sources


class WoundsAttribution(unittest.TestCase):
    def test_symmetric_frequency_and_amount(self):
        # Three casts of 20 vs two casts of 15. The interaction splits equally.
        self.assertEqual(sources.split(60, 3, 30, 2), (17.5, 12.5))
        self.assertEqual(sources.split(30, 2, 60, 3), (-17.5, -12.5))
        self.assertEqual(sources.split(60, 3, 40, 2), (20, 0))
        self.assertEqual(sources.split(60, 3, 30, 3), (0, 30))
        self.assertEqual(sources.split(0, 0, 0, 0), (0, 0))
        for args in [(10, 0, 0, 0), (0, 0, 2, 1), (10, 1, 0, 0)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                sources.split(*args)

    def test_equal_source_changes_leave_only_denominator_error(self):
        # Rust's extra baseline 100 DPS comes from autos. Each model gains
        # 10 bleed DPS and 20 Execute DPS, i.e. 15% vs 30% total gain.
        old = dict(dps=200, auto_dps=180)
        off = dict(simc_dps=100, simc_auto_attack_mh_dps=50, simc_auto_attack_oh_dps=30)
        for key in sources.DIRECT:
            (action,) = sources.SOURCES[key]
            for field, value in (("dps", 20), ("per_s", 1)):
                amount = value if key == "execute" else 0
                old[f"{key}_{field}"] = amount
                off[f"simc_{action}_{field}"] = amount
        new = dict(old, dps=230, wounds_dps=10, execute_dps=40, execute_per_s=2)
        on = dict(
            off,
            simc_dps=130,
            simc_deep_wounds_dps=10,
            simc_execute_dps=40,
            simc_execute_per_s=2,
        )
        parts = sources.breakdown(old, new, off, on)
        self.assertEqual(parts["execute"]["normalization"], -10)
        self.assertEqual(parts["wounds"]["normalization"], -5)
        self.assertEqual(
            sources.summary(parts),
            dict(rate=0, amount=0, auto=0, wounds=0, normalization=-15),
        )

    def test_all_grids_reconcile_with_signed_repeat_gains_and_two_bin_sources(self):
        folder = repeat.FOLDER
        phase = folder / "phase"
        result = sources.audit(folder)
        grids, actors = repeat.inputs(folder, phase)
        samples = repeat.audit(actors, folder / "repeat/execute.csv")
        expected = repeat.decompose(phase, samples)
        self.assertEqual(
            set(result), {(b, *pair) for b in (1, 2, 4) for pair in expected}
        )
        for (bins, profile, branch), parts in result.items():
            total = fsum(p["total"] for p in parts.values())
            self.assertAlmostEqual(total, fsum(sources.summary(parts).values()))
            if bins == 2:
                for key, value in expected[profile, branch].items():
                    self.assertAlmostEqual(parts[key]["total"], value)
        low = result[2, "low", "thane"]
        self.assertAlmostEqual(low["execute"]["rate"], 0.0584644, places=6)
        self.assertAlmostEqual(low["rampage"]["amount"], 0.0019715, places=6)
        self.assertAlmostEqual(low["execute"]["off_per_min"], -0.0859653, places=6)
        self.assertAlmostEqual(low["execute"]["on_per_min"], -0.0645509, places=6)


class Duration(unittest.TestCase):
    def test_equal_budgets_and_exclusive_reference_settings(self):
        folder = repeat.FOLDER
        self.assertEqual(repeat.N * repeat.SECONDS, duration.N * duration.SECONDS)
        grids, long, comparisons = duration.compare(folder)
        self.assertEqual(len(long), 8)
        phase = folder / "phase"
        expected = repeat.decompose(phase, long)
        for pair, totals in expected.items():
            short = comparisons[repeat.SECONDS, *pair]
            extended = comparisons[duration.SECONDS, *pair]
            for i, grid in enumerate(grids):
                for row in (short, extended):
                    self.assertAlmostEqual(
                        row["gain"] + row["errors"][i], grid[pair]["gain_pct"]
                    )
            for name, value in totals.items():
                self.assertAlmostEqual(extended["parts"][name]["total"], value)
        with self.assertRaises(ValueError):
            duration.compare(folder, folder / "repeat/execute.csv")

    def test_class_counts(self):
        key = ("low", "thane", 1)
        row = dict(
            simc_auto_attack_mh_per_s=0.25,
            simc_auto_attack_oh_per_s=0.25,
            simc_execute_per_s=0.5,
        )
        duration.check_counts({key: row}, 2, 6)
        for invalid in [
            dict(row, simc_auto_attack_oh_per_s=0.5),
            dict(row, simc_execute_per_s=0.49),
        ]:
            with self.assertRaises(ValueError):
                duration.check_counts({key: invalid}, 2, 6)

    def test_restore_primary_seed_if_external_check_fails(self):
        primary = repeat.base.SEED

        def fail(binary, text, n, seconds):
            self.assertEqual((n, seconds, repeat.base.SEED), (150, 12000, 301903))
            raise RuntimeError("interrupted")

        actor = {("low", "thane", 0): ("actor", "one", "two")}
        with (
            TemporaryDirectory() as work,
            patch.object(repeat.base, "verify_binary"),
            patch.object(repeat.base, "native", side_effect=fail),
        ):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                repeat.run(
                    actor, Path(work) / "temporary.csv", Path("simc"), **duration.BUDGET
                )
        self.assertEqual(repeat.base.SEED, primary)


if __name__ == "__main__":
    unittest.main()
