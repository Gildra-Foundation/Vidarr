"""Contract checks with synthetic and frozen aggregates. No SimC or Rust required."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_fury_wounds_repeat as repeat
import measure_fury_wounds as study
import test_verify_fury_rotation as fixtures
import verify_fury_rotation as base
import verify_fury_wounds as wounds


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def write(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def forecasts(bins=1, bleed=True):
    rows = read(study.EXECUTE / study.BASE)
    for r in rows:
        if bins != 1:
            r.update(weapon_bins=bins)
        if bleed:
            r.update(
                wounds_dps=120,
                dps=float(r["dps"]) + 120,
                wounds_uptime=0.7,
                wounds_ticks_per_s=0.7,
                wounds_effective_ticks_per_s=6 * float(r["execute_per_s"]),
            )
    return rows


def synthetic_reference(path):
    prior = read(study.EXECUTE / "execute-reference.csv")
    predictions = wounds.predictions(path)
    for row in prior:
        pair = row["profile"], row["branch"]
        obs = {k: float(v) for k, v in row.items() if k.startswith("simc_")}
        obs.update(
            simc_dps=obs["simc_dps"] + 100,
            simc_deep_wounds_dps=100,
            simc_deep_wounds_per_s=obs["simc_execute_per_s"],
            simc_wounds_ticks_per_s=0.72,
            simc_wounds_uptime=0.72,
            simc_wounds_refresh_per_s=0.03,
        )
        yield dict(
            **predictions[pair],
            **obs,
            n=300,
            seconds=1200,
            seed=base.SEED,
            actor_sha256=sha256(wounds.actor(*pair).encode()).hexdigest(),
            error_pct=100 * (float(predictions[pair]["dps"]) / obs["simc_dps"] - 1)
        )


class Wounds(unittest.TestCase):
    def test_repeat_is_bound_to_both_forecasts_and_both_sides_of_each_pair(self):
        folder = repeat.FOLDER
        phase = folder / "phase"
        grids, actors = repeat.inputs(folder, phase)
        path = folder / "repeat/execute.csv"
        samples = repeat.audit(actors, path)
        parts = repeat.decompose(phase, samples)
        for key, row in repeat.gains(grids, samples).items():
            self.assertAlmostEqual(sum(parts[key].values()), row["errors"][1], places=6)
            self.assertGreater(row["se_bound"], row["se_zero_cov"])
        original = read(path)
        with TemporaryDirectory() as work:
            copy = Path(work) / path.name
            for field in (
                "single_sha256",
                "double_sha256",
                "actor_sha256",
                "seed",
                "n",
                "simc_dps",
                "simc_wounds_ticks_per_s",
            ):
                invalid = [dict(original[0], **{field: "0"}), *original[1:]]
                write(copy, invalid)
                with self.subTest(field=field), self.assertRaises(ValueError):
                    repeat.audit(actors, copy)
            for invalid in [original[:-1], original + [original[0]]]:
                write(copy, invalid)
                with self.assertRaises(ValueError):
                    repeat.audit(actors, copy)

    def test_priority_and_scope(self):
        for pair in base.CASES:
            text = wounds.actor(*pair)
            self.assertEqual(
                text.replace("/136451:1", ""), base.actor(*pair, execute=True)
            )
            self.assertEqual(text.count("/136451:1"), 1)
            priority = "actions+=/execute,if=talent.deep_wounds\nactions+=/raging_blow\nactions+=/execute\n"
            self.assertEqual(priority in text, pair[1] == "thane")

    def test_rollover_total_phase_and_rage_before_simc(self):
        with TemporaryDirectory() as work:
            path = Path(work) / study.PREDICTION
            write(path, forecasts())
            self.assertEqual(len(wounds.predictions(path)), 4)
            with path.open() as stream, self.assertRaises(ValueError):
                base.predictions(stream, execute=True)
            for column in (
                "dps",
                "spent",
                "execute_phase",
                "wounds_effective_ticks_per_s",
                "wounds_ticks_per_s",
                "wounds_uptime",
                "wounds_dps",
            ):
                invalid = forecasts()
                invalid[-1][column] = 0
                write(path, invalid)
                with self.subTest(column=column), self.assertRaises(ValueError):
                    wounds.predictions(path)
            write(path, forecasts()[:-1])
            with self.assertRaises(ValueError):
                wounds.predictions(path)

    def test_count_parent_once_and_reconcile_rolling_ticks(self):
        report, p, _ = fixtures.Verification.with_execute()
        p["talents"] = wounds.Control.talents
        p["collected_data"]["dps"]["mean"] = 8
        dot = dict(
            name="deep_wounds",
            id=262115,
            school="physical",
            type="damage",
            compound_amount=1200,
            num_executes=dict(count=300, mean=30),
            num_refreshes=dict(count=300, mean=13),
            num_ticks=dict(count=300, mean=120),
            num_tick_results=dict(count=300, mean=120),
            total_tick_time=dict(count=300, mean=120),
            tick_results={
                k: dict(count=dict(mean=v), fight_actual_amount=dict(mean=600))
                for k, v in (("hit", 80), ("crit", 40))
            },
        )
        p["stats"].append(dot)
        values = wounds.reference(report, "low", "slayer")
        self.assertEqual(values["simc_deep_wounds_dps"], 1)
        self.assertEqual(values["simc_wounds_uptime"], 0.1)
        for key in (
            "num_executes",
            "num_ticks",
            "num_refreshes",
            "num_tick_results",
            "total_tick_time",
        ):
            with self.subTest(key=key), patch.dict(
                dot[key], mean=31
            ), self.assertRaises(ValueError):
                wounds.reference(report, "low", "slayer")

    def test_paired_grid_and_independent_bin_check(self):
        def fake(command, path):
            if path.name == study.REFERENCE:
                self.assertEqual(command[3], path.parent / study.PREDICTION)
                write(path, list(synthetic_reference(command[3])))
            else:
                self.assertEqual(command[:3], ["model", "5", "--execute"])
                write(
                    path,
                    forecasts(
                        next(
                            (
                                int(flag.split("=")[1])
                                for flag in command
                                if flag.startswith("--bins=")
                            ),
                            1,
                        ),
                        "--wounds" in command,
                    ),
                )
            return dict(
                file=path.name,
                seconds=1,
                max_rss_kib=256,
                sha256=sha256(path.read_bytes()).hexdigest(),
            )

        with TemporaryDirectory() as work, patch.object(
            study, "measure", side_effect=fake
        ):
            primary = Path(work) / "primary"
            precision = Path(work) / "precision"
            study.run("model", primary)
            study.run("model", precision, bins=2)
            records, cases = study.audit(primary)
            self.assertEqual(
                [r["file"] for r in records], [study.PREDICTION, study.REFERENCE]
            )
            self.assertFalse((precision / study.REFERENCE).exists())
            self.assertEqual(cases, study.audit(precision, 2, primary)[1])
            finer = Path(work) / "finer"
            study.run("model", finer, bins=4)
            self.assertFalse((finer / study.REFERENCE).exists())
            self.assertEqual(cases, study.audit(finer, 4, primary)[1])
            with self.assertRaises(ValueError):
                study.audit(finer, 2, primary)
            for baseline in read(study.EXECUTE / study.BASE):
                case = cases[baseline["profile"], baseline["branch"]]
                self.assertAlmostEqual(case["gain_pct"], 12000 / float(baseline["dps"]))
                self.assertAlmostEqual(
                    case["simc_gain_pct"], 10000 / (case["simc_dps"] - 100)
                )
                self.assertEqual(case["wounds_error"], 20)
            # Changing only the file digest cannot make a mismatched actor,
            # forecast, observed tick count or sample budget valid.
            ref = primary / study.REFERENCE
            for field in (
                "actor_sha256",
                "prediction_sha256",
                "simc_wounds_ticks_per_s",
                "n",
                "error_pct",
            ):
                invalid = list(synthetic_reference(primary / study.PREDICTION))
                invalid[0][field] = "bad"
                write(ref, invalid)
                records[-1]["sha256"] = sha256(ref.read_bytes()).hexdigest()
                write(primary / "measurements.csv", records)
                with self.subTest(field=field), self.assertRaises(ValueError):
                    study.audit(primary)


if __name__ == "__main__":
    unittest.main()
