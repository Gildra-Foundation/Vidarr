"""Aggregate fixtures with known hit, crit and partial tick composition."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_fury_cold_ticks as study
import measure_fury_cold as controls


def probe(mode, blood):
    n, seconds = study.PLAN[mode]
    _, actor = study.actor(mode, blood)
    off, on = study.full_hits(blood)
    # Nine ticks, three under Enrage. In the rotation one noncritical,
    # non-Enraged tick only has one second left.
    partial = 0.5 if mode == "rotation" else 0
    hit = (4 - partial) * off + 2 * on
    crit = 2 * (2 * off + on)
    return dict(
        mode=mode,
        bloodborne=blood,
        n=n,
        seconds=seconds,
        seed=study.base.SEED,
        forecast_sha256=study.paired.DIGEST,
        actor_sha256=sha256(actor.encode()).hexdigest(),
        applications=3,
        ticks=9,
        tick_seconds=2 * (9 - partial),
        damage=hit + crit,
        hit_count=6,
        hit_damage=hit,
        hit_min=off * (1 - partial),
        hit_max=on,
        crit_count=3,
        crit_damage=crit,
        crit_min=2 * off,
        crit_max=2 * on,
    )


class TickTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "ticks.csv"
        self.data = [probe(mode, blood) for mode in study.PLAN for blood in (0, 1)]

    def read(self, rows):
        with self.path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=study.COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return study.audit(self.path)

    def test_isolated_actor_changes_only_actions(self):
        for blood in (0, 1):
            _, a = study.actor("single", blood)
            _, b = study.actor("rotation", blood)
            self.assertEqual(
                [x for x in a.splitlines() if x.startswith("actions=")],
                ["actions=bloodthirst,if=time<1"],
            )
            self.assertNotIn("actions+=", a)

            def strip(text):
                return [
                    x
                    for x in text.splitlines()
                    if not x.startswith(("actions=", "actions+="))
                ]

            self.assertEqual(strip(a), strip(b))

    def test_hit_coefficients_do_not_round_fractional_ap(self):
        off, on = study.full_hits(0)
        self.assertAlmostEqual(off, 1268.19)
        self.assertAlmostEqual(on, 2062.5180495652176)
        for hit, boosted in zip((off, on), study.full_hits(1), strict=True):
            self.assertAlmostEqual(1.2 * hit, boosted)

    def test_crit_removal_partial_weight_and_additive_attribution(self):
        observed = self.read(self.data)["rotation", 1]
        off, on = study.full_hits(1)
        self.assertAlmostEqual(study.measured_share(observed, off, on), 3 / 8.5)
        duration = study.cold.N * study.cold.SECONDS
        rate = 9 / duration
        pred = dict(
            simc_gushing_effective_ticks_per_s=8.5 / duration,
            simc_gushing_dps=observed["damage"] / duration,
            simc_gushing_per_s=3 / duration,
            gushing_effective_ticks_per_s=rate,
            gushing_dps=rate * (off + on) * 0.5 * (1 + study.CRIT),
        )
        parts = study.decompose(pred, observed, 1)
        self.assertAlmostEqual(parts["rust_share"], 0.5)
        self.assertAlmostEqual(parts["share_gap_pp"], 100 * (0.5 - 3 / 8.5))
        self.assertAlmostEqual(
            parts["gap_dps"],
            sum(parts[k] for k in ("rate_dps", "enrage_dps", "crit_dps")),
        )
        with self.assertRaisesRegex(ValueError, "original M70"):
            study.decompose(dict(pred, simc_gushing_per_s=0), observed, 1)

    def test_reject_rounded_ticks_duplicate_actor_and_missing_rows(self):
        for invalid in [self.data[:-1], [*self.data, self.data[0]]]:
            with self.assertRaises(ValueError):
                self.read(invalid)
        for idx, key, value in [
            (0, "hit_max", 2063),
            (1, "actor_sha256", "other"),
            (1, "forecast_sha256", "other"),
            (2, "hit_min", 634.09),
            (3, "tick_seconds", 18),
            (3, "crit_count", 4),
            (3, "damage", 1),
        ]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                data = list(self.data)
                data[idx] = {**data[idx], key: value}
                self.read(data)

    def test_replay_preserves_frozen_reference_and_skips_native(self):
        folder = study.paired.FOLDER
        with patch.object(study.base, "native") as native:
            self.assertEqual(
                study.forecasts(folder), study.forecasts(folder, folder / "resolution")
            )
            with self.assertRaises(FileNotFoundError):
                study.run(self.path.parent, self.path, Path("unused"))
        native.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_corrected_resolution_reuses_the_original_measurements(self):
        folder = study.paired.FOLDER
        directory = folder / "ticks/resolution"
        with patch.object(study.base, "native") as native:
            original = study.forecasts(folder)
            revised = study.forecasts(folder, directory)
            measured = study.audit(folder / "ticks/sample.csv")
            for blood in (0, 1):
                old, new = original[1, blood], revised[1, blood]
                self.assertEqual(old["simc_gushing_dps"], new["simc_gushing_dps"])
                self.assertNotEqual(old["gushing_dps"], new["gushing_dps"])
                for forecast in (old, new):
                    study.decompose(forecast, measured["rotation", blood], blood)
            with self.assertRaisesRegex(ValueError, "requires --refined"):
                controls.audit(folder, resolution=directory)
            with patch.object(controls, "measure") as measure, self.assertRaises(
                FileExistsError
            ):
                controls.refine(Path("unused"), folder, self.path.parent)
            measure.assert_not_called()
        native.assert_not_called()


if __name__ == "__main__":
    unittest.main()
