"""Synthetic regressions for the fixed-reference grid comparison."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check_fury_blood_resolution as study
from test_fury_blood import sample, write


class BloodResolution(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def inputs(self, health=15, grid=(2, 2)):
        rows = []
        for pair in study.CASES:
            for flags in study.blood.TALENTS:
                row = sample(health, pair, flags)
                if grid != study.ORIGINAL:
                    row.update(grid={2: "Two", 5: "Five"}[grid[0]], weapon_bins=grid[1])
                rows.append(row)
        return rows

    def load(self, rows, health=15, grid=(2, 2)):
        path = self.folder / study.files(grid)[health]
        write(path, rows)
        return study.forecast(path, health, grid)

    def test_exact_grid_and_coverage(self):
        for grid in (study.ORIGINAL, *study.GRIDS):
            for h in study.blood.PHASES:
                rows = self.inputs(h, grid)
                self.assertEqual(len(self.load(rows, h, grid)), 16)
        rows = self.inputs()
        for bad in [
            rows[:-1],
            rows + rows[:1],
            self.inputs(100),
            self.inputs(grid=study.ORIGINAL),
            self.inputs(grid=(2, 3)),
            [dict(r, extra=5) for r in rows],
        ]:
            with self.assertRaises(ValueError):
                self.load(bad)

    def test_diagnostics_and_talent_isolation(self):
        rows = self.inputs()
        for key, value in [
            ("grid", "Five"),
            ("weapon_bins", 1),
            ("profile", "unexpected"),
            ("scent_of_blood", 2),
            ("heroes", 0),
            ("execute_phase", 0),
            ("states", 0),
            ("links", 99),
            ("links", 2**24 + 1),
            ("residual", 1e-8),
            ("idle", -1),
            ("enrage", 1.01),
            ("dps", 1),
            ("generated", "nan"),
            ("enrage", 0.6),
            ("rampage_per_s", 0.2),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.load([*rows[:-1], {**rows[-1], key: value}])
        with self.assertRaises(ValueError):
            self.load([*rows[:-1], dict(rows[-1], states=2**20 + 1, links=2**21)])

    def test_external_means_are_joined_by_key_and_rebased_for_each_grid(self):
        forecasts = self.load(self.inputs())
        refs = {
            k: dict(n=300, simc_dps=r["dps"] * 2, simc_se=1, dps=0, error_pct=123)
            for k, r in reversed(forecasts.items())
        }
        results = study.compare(forecasts, refs)
        self.assertEqual(study.summarize(results, None), (16, 50, 50, 0, 12, 0, 0))
        for branch in ("thane", "slayer"):
            self.assertEqual(study.summarize(results, branch), (8, 50, 50, 0, 6, 0, 0))
        focus = study.WORST
        refs[focus]["simc_dps"] = forecasts[focus]["dps"] + 1
        updated = study.compare(forecasts, refs)
        self.assertTrue(updated[focus]["inside"])
        self.assertAlmostEqual(
            updated[focus]["gain_pp"], 100 * (706 / 700 - 707 / 1400)
        )
        self.assertAlmostEqual(updated[focus]["bt"], 100 * 4 / 700)
        refs.pop(focus)
        with self.assertRaises(ValueError):
            study.compare(forecasts, refs)

    def test_measurement_manifest_is_optional_but_checked_when_present(self):
        records = []
        for grid in study.GRIDS:
            for i, name in enumerate(study.files(grid).values()):
                data = name.encode()
                (self.folder / name).write_bytes(data)
                records.append(
                    dict(
                        file=name,
                        seconds=i + 0.5,
                        max_rss_kib=i + 128,
                        sha256=sha256(data).hexdigest(),
                    )
                )

        def read():
            return study.measurements(self.folder, study.GRIDS, optional=True)

        self.assertEqual(read(), {})
        path = self.folder / "measurements.csv"
        write(path, records)
        self.assertEqual(read(), {grid: (2, 129) for grid in study.GRIDS})
        for bad in [
            records[:-1],
            records + records[:1],
            *[
                [*records[:-1], {**records[-1], key: value}]
                for key, value in [
                    ("sha256", "bad"),
                    ("max_rss_kib", 0),
                    ("seconds", 0),
                    ("seconds", "inf"),
                ]
            ],
        ]:
            write(path, bad)
            with self.assertRaises(ValueError):
                read()


if __name__ == "__main__":
    unittest.main()
