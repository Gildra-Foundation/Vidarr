"""Synthetic paired controls for Cold Steel. No native calls."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_fury_cold_pairs as study


def sample():
    hashes = [sha256(text.encode()).hexdigest() for text in study.actors()]
    for i, seed in enumerate(study.SEEDS):
        for on in (0, 1):
            values = dict.fromkeys(study.METRICS, 0.0)
            values.update(simc_enrage_fraction=0.5, simc_se=1.0)
            for a in study.ACTIONS:
                if a not in ("whirlwind", "slayers_strike"):
                    values[f"simc_{a}_dps"] = 10 + i
                    values[f"simc_{a}_per_s"] = 0.2
            # Proportional total with opposite variation in the two sources.
            total = sum(values[f"simc_{a}_dps"] for a in study.ACTIONS)
            wound = (1 + i * 0.01) * on
            values["simc_bloodthirst_dps"] += on * 0.03 * total - wound
            values["simc_bloodthirst_per_s"] += on * 0.01
            values.update(
                simc_dps=total * (1 + on * 0.03),
                simc_gushing_dps=wound,
                simc_gushing_per_s=0.05 * on,
                simc_gushing_effective_ticks_per_s=0.14 * on,
                simc_gushing_uptime=0.28 * on,
            )
            yield dict(
                seconds=study.SECONDS,
                n=study.N,
                seed=seed,
                both=on,
                actor_sha256=hashes[on],
                forecast_sha256=study.DIGEST,
                elapsed_s=1.0,
                **values,
            )


class ColdPairs(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.temp = Path(work.name)
        self.path = self.temp / "sample.csv"

    def audit(self, records):
        with self.path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=study.COLUMNS)
            writer.writeheader()
            writer.writerows(records)
        return study.audit(self.path)

    def test_paired_ratio_retains_covariance_and_source_decomposition(self):
        self.assertNotIn(study.base.SEED, study.SEEDS)
        pairs = self.audit(reversed(list(sample())))
        forecasts = (dict(dps=100), dict(gain_pct=3.1, gushing_dps=1))
        result = study.summary(forecasts, pairs)
        gain, bleed, other = result.values()
        self.assertAlmostEqual(gain["mean"], 3.0)
        self.assertAlmostEqual(gain["se"], 0.0)
        self.assertFalse(gain["inside"])
        self.assertGreater(bleed["se"], 0)
        self.assertAlmostEqual(bleed["se"], other["se"])
        self.assertAlmostEqual(bleed["hi"] - bleed["mean"], 2.13145 * bleed["se"])
        self.assertAlmostEqual(gain["gap"], bleed["gap"] + other["gap"])

    def test_per_tick_ratio_keeps_the_same_denominator_as_the_damage(self):
        pairs = self.audit(sample())
        for i, (_, on) in enumerate(pairs):
            rate = 0.1 + 0.001 * i
            on.update(
                simc_gushing_effective_ticks_per_s=rate, simc_gushing_dps=600 * rate
            )
        results = study.wound_rates(pairs)
        self.assertAlmostEqual(results["per_tick"][0], 600)
        self.assertAlmostEqual(results["per_tick"][1], 0)
        self.assertGreater(results["gushing_effective_ticks_per_s"][1], 0)
        with self.assertRaises(ValueError):
            study.wound_rates(pairs[:-1])

    def test_reject_incomplete_pairs_changed_metadata_and_unbalanced_damage(self):
        records = list(sample())
        for data in (records[1:], [*records, records[0]]):
            with self.assertRaises(ValueError):
                self.audit(data)
        for k, v in (
            ("actor_sha256", "other"),
            ("forecast_sha256", "other"),
            ("seed", 0),
            ("n", 300),
            ("simc_gushing_uptime", 0),
            ("simc_dps", 1000),
            ("simc_execute_per_s", 0.100001),
        ):
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.audit([records[0], {**records[1], k: v}, *records[2:]])

    def test_forecast_validation_precedes_native(self):
        with patch.object(study.base, "native") as native, self.assertRaises(
            FileNotFoundError
        ):
            study.run(self.temp, self.path, Path("unused"))
        native.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_failure_restores_seed_and_preserves_existing_file(self):
        saved = study.base.SEED
        with patch.object(study, "frozen"), patch.object(
            study.base, "verify_binary"
        ), patch.object(study.base, "native", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                study.run(self.temp, self.path, Path("unused"))
            self.assertEqual(study.base.SEED, saved)
            with self.assertRaises(FileExistsError):
                study.run(self.temp, self.path, Path("unused"))


if __name__ == "__main__":
    unittest.main()
