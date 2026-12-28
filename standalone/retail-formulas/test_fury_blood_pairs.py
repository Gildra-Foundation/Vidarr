"""Invariant checks for independent seed batches and the paired gain estimate."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_fury_blood_pairs as study


def sample():
    digests = [sha256(c.actor("high").encode()).hexdigest() for c in study.actors()]
    for seconds, seed in study.plan():
        for on in (0, 1):
            values = {k: 1.0 for k in study.METRICS}
            values["simc_bloodthirst_dps"] += 0.1 * on
            values["simc_raging_blow_dps"] += 0.05 * on
            values["simc_dps"] = len(study.ACTIONS) + 0.15 * on
            yield dict(
                seconds=seconds,
                seed=seed,
                n=study.BUDGET[seconds],
                both=on,
                actor_sha256=digests[on],
                forecast_sha256=study.DIGEST,
                elapsed_s=1.0,
                **values
            )


class BloodPairs(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.temp = Path(work.name)
        self.path = self.temp / "data.csv"

    def audit(self, records):
        with self.path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=study.COLUMNS)
            writer.writeheader()
            writer.writerows(records)
        return study.audit(self.path)

    def test_equal_budgets_and_disjoint_seeds(self):
        seeds = [seed for _, seed in study.plan()]
        self.assertEqual(len(seeds), 32)
        self.assertEqual(len(set(seeds)), 32)
        self.assertNotIn(study.base.SEED, seeds)
        blocks = self.audit(reversed(list(sample())))
        for seconds, rows in blocks.items():
            self.assertEqual(len(rows), 16)
            self.assertEqual(seconds * study.BUDGET[seconds] * len(rows), 1152000)
            result = study.summary(rows)
            self.assertAlmostEqual(
                result["gain_pp"][0], result["bt_pp"][0] + result["rb_pp"][0]
            )
            self.assertEqual(result["gain_pp"][1], 0)

    def test_missing_duplicate_unpaired_or_mismatched_rows_are_rejected(self):
        records = list(sample())
        for invalid in [records[:-1], [records[0], *records]]:
            with self.assertRaises(ValueError):
                self.audit(invalid)
        for k, bad in dict(
            actor_sha256="changed",
            forecast_sha256="changed",
            seed=0,
            n=12,
            simc_dps=999,
            simc_se="nan",
            simc_execute_per_s=2,
            simc_auto_attack_mh_per_s=1.5,
            simc_rampage_per_s=1.00001,
        ).items():
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.audit([records[0], dict(records[1], **{k: bad}), *records[2:]])

    def test_ratio_of_means_retains_pair_covariance(self):
        def pair(a, b):
            return dict(simc_dps=a), dict(simc_dps=b)

        # Correlated variation cancels when every pair is proportional.
        self.assertEqual(study.gain([pair(100, 110), pair(300, 330)]), (10, 0))
        g, se = study.gain([pair(100, 100), pair(300, 320)])
        # g = 20 / 400. The normalized residuals are -5/200 and 5/200.
        self.assertAlmostEqual(g, 5)
        self.assertAlmostEqual(se, 2.5)

    def test_forecast_validation_precedes_native_process(self):
        (self.temp / "blood-15.csv").write_bytes(b"changed")
        with patch.object(study.base, "native") as native, self.assertRaisesRegex(
            ValueError, "forecasts"
        ):
            study.run(self.temp, self.path, Path("unused"))
        native.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_sequential_failure_restores_seed_and_protects_existing_results(self):
        old = study.base.SEED
        with patch.object(study, "frozen"), patch.object(
            study.base, "verify_binary"
        ), patch.object(study, "observe", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                study.run(self.temp, self.path, Path("unused"))
            self.assertEqual(study.base.SEED, old)
            previous = self.path.read_bytes()
            with self.assertRaises(FileExistsError):
                study.run(self.temp, self.path, Path("unused"))
            self.assertEqual(previous, self.path.read_bytes())

    def test_missing_scent_requires_zero_rampage_casts(self):
        player = dict(buffs=[], stats=[dict(name="rampage", num_executes={"mean": 1})])
        with patch.object(
            study.base, "native", return_value=dict(sim={"players": [player]})
        ):
            with self.assertRaisesRegex(ValueError, "absent Scent"):
                study.observe(Path("unused"), study.actors()[1], "", 6, 12000)


if __name__ == "__main__":
    unittest.main()
