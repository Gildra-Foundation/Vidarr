"""Contract checks with generated predictions and artificial aggregate reports."""

from contextlib import redirect_stdout
import csv
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_slayer as slayer
import verify_fury_rotation as base
import verify_fury_sudden as sudden
from test_check_rotation_report import pair, write
from test_measure_fury_sudden import read
from test_verify_fury_sudden import fixture


def forecasts(health, demise):
    result = []
    for profile in base.PROFILES:
        pred, _ = pair(profile, "slayer", True, "Five", 5, execute=True)
        pred.update(
            execute_phase=int(health == 15),
            sd_per_s=0.12,
            sd_consumed_per_s=0.1 if health == 100 else 0.08,
            sd_uptime=0.15,
            sd_tries_per_s=0.7,
        )
        if demise:
            pred.update(demise_per_s=0.033333333, sd_rppm_per_s=0.086666667)
        result.append(pred)
    return result


def native_fixture(health, demise):
    report = fixture()
    sim = report["sim"]
    sim["targets"][0]["name"] = f"execute_target_{health}"
    player = sim["players"][0]
    player["talents"] = slayer.TALENTS[demise]
    player["stats"].append(
        dict(name="slayers_strike", num_executes={"mean": 60}, compound_amount=1200)
    )
    player["collected_data"]["dps"]["mean"] = 8
    player["buffs"].append(
        dict(
            name="executioner",
            spell=445584,
            uptime=50,
            stack_uptime=dict(mean=0.55, min=0, max=1.5, data=[0.55] * 1200),
        )
    )
    if demise:
        player["buffs"].append(
            dict(
                name="imminent_demise",
                spell=445606,
                uptime=80,
                start_count=8,
                refresh_count=22 if health == 100 else 11,
            )
        )
    return report


def sample(health, demise):
    return sudden.reference(
        native_fixture(health, demise),
        "low",
        "slayer",
        300,
        1200,
        slayer.control(health, demise),
    )


class Slayer(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "bundle"

    def test_build_signatures_and_consumption(self):
        for health in (100, 15):
            for demise in (False, True):
                text = slayer.actor("low", health, demise)
                self.assertIn(f"enemy_fixed_health_percentage={health}\n", text)
                self.assertIn("/112301:1\n", text)
                self.assertIn("hero_talents=117411:1", text)
                self.assertEqual("/117385:1" in text, demise)
                values = sample(health, demise)
                self.assertEqual(set(values), slayer.METRICS)
                consumed = values["simc_sd_consumed_per_s"]
                if health == 100:
                    self.assertEqual(consumed, 30 / 1200)
                elif demise:
                    self.assertEqual(consumed, 19 / 1200)
                else:
                    self.assertIsNone(consumed)
                self.assertEqual(values["simc_sd_per_s"], 31 / 1200)
                self.assertAlmostEqual(values["simc_executioner_mean_stacks"], 0.55)
                self.assertEqual(values["simc_execute_cost"], 30)
        for health, demise in ((15, False), (100, True)):
            with self.assertRaises(ValueError):
                sudden.reference(
                    native_fixture(100, False),
                    "low",
                    "slayer",
                    300,
                    1200,
                    slayer.control(health, demise),
                )

    def test_prediction_invariants(self):
        self.folder.mkdir()
        write(self.folder / "slayer-100.csv", forecasts(100, True))
        for change in (
            dict(execute_phase=0),
            dict(branch="thane"),
            dict(heroes=0),
            dict(grid="One"),
            dict(executioner_mean_stacks=5),
            dict(executioner_bonus_dps=120),
            dict(slayer_dps=200),
            dict(rampage_per_s=0.2),
            dict(sd_consumed_per_s=0.2),
            dict(sd_rppm_per_s=0.12),
            dict(demise_per_s=0.02, sd_rppm_per_s=0.10),
        ):
            table = forecasts(15, True)
            table[0].update(change)
            write(self.folder / "slayer-15.csv", table)
            with self.subTest(change=change), self.assertRaises(ValueError):
                slayer.predictions(self.folder, True)

    def bundle(self, demise):
        commands = []

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100, demise))
            else:
                references = []
                for (health, profile), pred in slayer.predictions(
                    self.folder, demise
                ).items():
                    values = sample(health, demise)
                    references.append(
                        dict(
                            **pred,
                            **values,
                            n=300,
                            seconds=1200,
                            seed=base.SEED,
                            actor_sha256=sha256(
                                slayer.actor(profile, health, demise).encode()
                            ).hexdigest(),
                            error_pct=100
                            * (float(pred["dps"]) / values["simc_dps"] - 1),
                        )
                    )
                write(path, list(reversed(references)))
            return dict(
                file=path.name,
                seconds=0.1,
                max_rss_kib=100,
                sha256=sha256(path.read_bytes()).hexdigest(),
            )

        with patch.object(slayer, "measure", side_effect=fake):
            slayer.run("model", self.folder, "simc", demise)
            with self.assertRaises(FileExistsError):
                slayer.run("model", self.folder, "simc", demise)
        return commands

    def test_both_predictions_before_one_control(self):
        commands = self.bundle(True)
        self.assertEqual(len(commands), 3)
        common = ["model", "5", "--slayer-only", "--heroes", "--sudden"]
        self.assertEqual(commands[0], [*common, "--demise"])
        self.assertEqual(commands[1], [*common, "--execute", "--demise"])
        self.assertEqual(
            commands[2][-5:], ["--reference", self.folder, "--simc", "simc", "--demise"]
        )
        records, cases = slayer.audit(self.folder, True)
        self.assertEqual(len(cases), 4)
        self.assertEqual(cases[15, "low"]["simc_sd_consumed_per_s"], 19 / 1200)
        with self.assertRaisesRegex(ValueError, "columns"):
            slayer.audit(self.folder, False)
        path = self.folder / records[0]["file"]
        path.write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            slayer.audit(self.folder, True)

    def test_two_bin_predictions_are_separate_from_the_single_bin_controls(self):
        self.folder.mkdir()
        for h in slayer.HEALTH:
            write(
                self.folder / f"demise-{h}.csv",
                [dict(r, weapon_bins=2) for r in forecasts(h, True)],
            )
        self.assertEqual(
            len(slayer.predictions(self.folder, True, prefix="demise", bins=2)), 4
        )
        with self.assertRaises(ValueError):
            slayer.predictions(self.folder, True, prefix="demise", bins=3)
        with self.assertRaises(ValueError):
            slayer.predictions(self.folder, True, prefix="demise")

    def test_extended_control_keeps_both_frozen_predictions(self):
        self.bundle(False)
        source = read(self.folder / slayer.REFERENCE)
        ref = self.folder.parent / "extended.csv"
        write(ref, [dict(r, n=1800) for r in source])
        self.assertEqual(
            slayer.audit_reference(self.folder, False, ref, 1800),
            slayer.audit(self.folder)[1],
        )
        with self.assertRaises(ValueError):
            slayer.audit_reference(self.folder, False, ref, 300)
        write(ref, [dict(r, n=1800, prediction_sha256="wrong") for r in source])
        with self.assertRaises(ValueError):
            slayer.audit_reference(self.folder, False, ref, 1800)

    def test_rehashed_reference_changes(self):
        self.bundle(False)
        report = slayer.audit(self.folder)
        out = io.StringIO()
        with redirect_stdout(out):
            slayer.show(*report)
        self.assertIn("15% low", out.getvalue())
        path = self.folder / slayer.REFERENCE
        source = read(path)
        manifest = self.folder / slayer.MANIFEST
        records = read(manifest)
        for change in (
            dict(n=3),
            dict(health_pct=100),
            dict(actor_sha256="wrong"),
            dict(simc_sd_consumed_per_s=0),
            dict(simc_execute_cost=0),
            dict(simc_executioner_fraction=0),
            dict(simc_execute_dps=5),
            dict(prediction_sha256="wrong"),
            dict(error_pct=0),
        ):
            write(path, [dict(source[0], **change), *source[1:]])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                slayer.audit(self.folder)
