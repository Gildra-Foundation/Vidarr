"""Offline-only checks for the eight hybrid Thane estimates."""

from contextlib import redirect_stdout
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_fury_hybrid as study


def sample(key):
    health, profile, power = key
    return dict(
        health=health,
        profile=profile,
        power=power,
        seed=777,
        batches=16,
        warmup=2,
        cycles=10,
        dps=1000 + 100 * power,
        se=5,
        lightning_dps=120,
        avatar_uptime=0.25,
        power_procs_per_s=0.03 * power,
        storm_procs_per_s=0.01,
        # Finite groups can end with a different amount of rage.
        generated=9,
        refunded=0.12,
        spent=9.09,
        wasted=0.01,
        steps=11000,
    )


def write(path, rows):
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


class HybridStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.forecast = self.folder / study.FILE
        self.rows = [sample(k) for k in study.CASES]

    def save(self, rows, **changes):
        write(self.forecast, rows)
        record = dict(
            file=study.FILE,
            seconds=0.123456,
            max_rss_kib=512,
            sha256=sha256(self.forecast.read_bytes()).hexdigest(),
        )
        write(self.folder / "measurements.csv", [{**record, **changes}])

    def test_exact_cases_and_consistent_parameters(self):
        for bad in [
            self.rows[:-1],
            self.rows + self.rows[:1],
            [dict(r, extra=0) for r in self.rows],
        ]:
            self.save(bad)
            with self.assertRaises(ValueError):
                study.read(self.folder)
        for key, value in [
            ("health", 20),
            ("profile", "other"),
            ("power", 2),
            ("seed", 99),
            ("warmup", 0),
            ("cycles", 0),
            ("batches", 1),
            ("batches", 10),
            ("steps", 1),
            ("se", -1),
            ("se", "nan"),
            ("spent", "inf"),
            ("dps", 0),
            ("avatar_uptime", 1.01),
            ("lightning_dps", 2000),
            ("power_procs_per_s", 0.5),
        ]:
            with self.subTest(key=key):
                self.save([{**self.rows[0], key: value}, *self.rows[1:]])
                with self.assertRaises(ValueError):
                    study.read(self.folder)

    def test_manifest_and_forecast_checked_before_opening_controls(self):
        with patch.object(study, "archive") as old:
            for changes in [
                dict(file="other"),
                dict(seconds=0),
                dict(max_rss_kib=0),
                dict(sha256="wrong"),
            ]:
                self.save(self.rows, **changes)
                with self.assertRaises(ValueError):
                    study.audit(self.folder)
            self.save(self.rows[:-1])
            with self.assertRaises(ValueError):
                study.audit(self.folder)
            old.assert_not_called()

    def test_marginal_intervals_use_group_se_once(self):
        for n, t in [(2, 12.706205), (3, 4.302653), (16, 2.131450), (300, 1.967930)]:
            self.assertAlmostEqual(study.critical(n, 1), t, places=5)
        self.assertAlmostEqual(study.critical(300, 2), 2.2527469, places=6)
        lo, hi = study.bounds(self.rows[0], 1)
        self.assertAlmostEqual(hi, 1000 + 2.13144954556 * 5)
        self.assertAlmostEqual(lo, 1000 - 2.13144954556 * 5)
        self.assertEqual(study.bounds(dict(dps=1000), 1), (1000, 1000))

    def test_each_gain_uses_its_own_baseline_and_both_sampling_uncertainties(self):
        hybrid = {k: sample(k) for k in reversed(study.CASES)}
        fixed = {k: dict(dps=2000 + 160 * k[2]) for k in study.CASES}
        sampled = {k: dict(r, se=10, batches=300) for k, r in fixed.items()}
        dps, points = study.compare(hybrid, fixed)
        key = study.PAIRS[0]
        self.assertAlmostEqual(points[key].value, 2)
        self.assertAlmostEqual(dps[(*key, 0)].value, -50)
        self.assertFalse(dps[(*key, 0)].inside)
        z = study.critical(16, 2)
        self.assertAlmostEqual(
            points[key].low, 100 * ((1100 - 5 * z) / (1000 + 5 * z) - 1.08)
        )
        _, other = study.compare(hybrid, sampled)
        z, t = study.critical(16, 4), study.critical(300, 4)
        self.assertAlmostEqual(
            other[key].high,
            100 * ((1100 + 5 * z) / (1000 - 5 * z) - (2160 - 10 * t) / (2000 + 10 * t)),
        )
        self.assertLess(other[key].low, points[key].low)
        self.assertTrue(other[key].inside)
        hybrid[(*key, 0)]["se"] = 1000
        _, noisy = study.compare(hybrid, sampled)
        self.assertFalse(noisy[key].resolved)
        self.assertFalse(noisy[key].inside)
        self.assertEqual(study.summary([-2, 4]), (2, 3, 4))

    def test_two_rust_forecasts_require_separate_seeds(self):
        self.save(self.rows)
        with self.assertRaisesRegex(ValueError, "different seed"):
            study.audit(self.folder, self.folder)
        other = self.folder / "repeat"
        other.mkdir()
        write(other / study.FILE, [dict(r, seed=123) for r in self.rows])
        with (self.folder / "measurements.csv").open() as stream:
            (record,) = csv.DictReader(stream)
        record["sha256"] = sha256((other / study.FILE).read_bytes()).hexdigest()
        write(other / "measurements.csv", [record])
        with redirect_stdout(StringIO()) as out:
            study.audit(self.folder, other)
        self.assertIn("DPS_pct 8 mean_abs=0.0000000", out.getvalue())
        self.assertIn("gain_pp 4 mean_abs=0.0000000", out.getvalue())

    def test_archived_controls_are_separate_and_cli_is_offline(self):
        self.save(self.rows[::-1])
        with patch(
            "subprocess.Popen",
            side_effect=AssertionError("unexpected external process"),
        ), redirect_stdout(StringIO()) as out:
            study.audit(self.folder)
            _, analytic, external = study.archive()
        self.assertNotEqual(
            analytic[study.CASES[0]]["dps"], external[study.CASES[0]]["dps"]
        )
        self.assertNotIn("generated", external[study.CASES[0]])
        self.assertIn("storm_procs_per_s", external[study.CASES[0]])
        self.assertIn("spent", external[study.CASES[0]])
        text = out.getvalue()
        self.assertEqual(text.count("DPS_pct 8 mean_abs"), 2)
        self.assertEqual(text.count("gain_pp 4 mean_abs"), 2)
        self.assertEqual(text.count("power_procs_per_s 4 mean_abs"), 2)
        self.assertEqual(text.count("generated 8 mean_abs"), 1)
        self.assertIn("steps_total 88000", text)
        self.assertIn("0.123456", text)
        self.assertIn("512", text)


if __name__ == "__main__":
    unittest.main()
