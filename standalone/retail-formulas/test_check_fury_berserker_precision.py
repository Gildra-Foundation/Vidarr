"""Small synthetic checks for matched ranks and weapon phase bins."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check_fury_berserker_precision as check
from test_check_rotation_report import write
from test_measure_fury_berserker import forecasts


class Precision(unittest.TestCase):
    def test_reuse_keeps_both_forecasts_in_order(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "reuse").mkdir()
            path = folder / "reuse" / check.study.MANIFEST
            records = [
                dict(file=name, seconds="1", max_rss_kib="100", sha256="123")
                for name in ("a", "b")
            ]
            write(path, records)
            self.assertEqual(check.reuse(folder, records), records)
            for batch in (
                records[::-1],
                records[:1],
                [records[0], dict(records[1], sha256="456")],
            ):
                write(path, batch)
                with self.assertRaises(ValueError):
                    check.reuse(folder, records)

    def test_require_complete_two_bin_pairs(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            rows = [dict(row, weapon_bins=2) for row in forecasts(15)]
            keys = {
                (15, r["profile"], "slayer", 1, 0, r["berserker_rank"]) for r in rows
            }

            def read(batch):
                write(path, batch)
                return check.two_bins(
                    path.parent, check.berserker.SERIES, path.name, keys
                )

            self.assertEqual(read(rows[::-1]).keys(), keys)
            for batch in (
                rows[1:],
                rows + rows[:1],
                [dict(rows[0], weapon_bins=1), *rows[1:]],
                [dict(rows[0], execute_phase=0), *rows[1:]],
            ):
                with self.assertRaises(ValueError):
                    read(batch)

    def test_gain_uses_each_grids_own_denominator(self):
        forecasts, prior, refs, old = {}, {}, {}, {}
        for profile, scale in (("low", 1), ("high", 2)):
            base = 15, profile, "slayer", 1, 0
            old[base] = {"simc_dps": 100 * scale}
            prior[base] = dict(
                dps=80 * scale,
                rampage_per_s=0.1,
                execute_per_s=0.2,
                generated=8,
                spent=8,
                wasted=0,
            )
            for rank in range(1, 5):
                key = (*base, rank)
                forecasts[key] = dict(
                    prior[base], dps=100 * scale, berserk_mean_stacks=0.8
                )
                refs[key] = dict(
                    simc_dps=125 * scale,
                    simc_rampage_per_s=0.12,
                    simc_berserk_mean_stacks=0.75,
                )
        for total, gain, rate, stacks in check.differences(
            forecasts, prior, refs, old
        ).values():
            self.assertAlmostEqual(total, -20)
            self.assertAlmostEqual(gain, 0)
            self.assertAlmostEqual(rate, -0.02)
            self.assertAlmostEqual(stacks, 0.05)
        prior[base]["rampage_per_s"] = 0.2
        with self.assertRaisesRegex(ValueError, "baseline rampage_per_s"):
            check.differences(forecasts, prior, refs, old)


if __name__ == "__main__":
    unittest.main()
