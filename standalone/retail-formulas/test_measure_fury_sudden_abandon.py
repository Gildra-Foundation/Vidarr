"""Offline Slayer checks for Sudden Death with Reckless Abandon, without heroes."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_cooldowns as study
import measure_fury_sudden_abandon as measure
import verify_fury_abandon as abandon
import verify_fury_cooldowns as cd
import verify_fury_rotation as base
import verify_fury_sudden_abandon as verify
from test_check_rotation_report import write
from test_measure_fury_abandon import forecasts as ordinary
from test_measure_fury_sudden import read
from test_verify_fury_abandon import fixture as ordinary_report


def forecasts(health):
    result = []
    for row in ordinary(15):
        if row["branch"] != "slayer":
            continue
        # Every Execute consumes a stack at full health. Below 20%,
        # additional casts are legal without a successful proc.
        casts = 0.024 if health == 100 else 0.1
        row.update(
            execute_phase=int(health == 15),
            execute_per_s=casts,
            execute_spend=30 * casts,
            spent=8 + 30 * casts,
            generated=8 + 30 * casts,
            sd_per_s=0.025,
            sd_consumed_per_s=0.024,
            sd_tries_per_s=0.36,
            sd_uptime=0.06,
        )
        result.append(row)
    return result


def fixture(profile, control):
    report = ordinary_report(profile, "slayer", abandon.Control(15, 1, 0))
    sim = report["sim"]
    sim["targets"][0]["name"] = f"execute_target_{control.health}"
    player = sim["players"][0]
    player["talents"] = control.talents
    player["buffs"].append(
        dict(
            name="sudden_death",
            spell=52437,
            uptime=6,
            start_count=27 if control.health == 100 else 15,
            refresh_count=4,
        )
    )
    return report


class SuddenAbandon(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_only_new_entry_is_sudden_death_and_both_phases_have_execute(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def bits(text):
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        # M70 node 90430, a purchased full rank replacing an unselected bit.
        old = bits(abandon.TALENTS[0])
        self.assertEqual(old[292], "0")
        self.assertEqual(verify.MODES, (("slayer", 1, 0),))
        for h in cd.HEALTH:
            control = verify.Control(h, 1, 0)
            self.assertEqual(
                bits(control.talents), old[:292] + "1100" + old[293:] + "000"
            )
            for p in base.PROFILES:
                actor = verify.actor(p, "slayer", control)
                ordinary_actor = abandon.actor(p, "slayer", abandon.Control(15, 1, 0))
                self.assertEqual(actor.count("/112301:1"), 1)
                self.assertEqual(
                    actor.replace("/112301:1", ""),
                    ordinary_actor.replace("target_15", f"target_{h}").replace(
                        "percentage=15", f"percentage={h}"
                    ),
                )
        for branch, reck, avatar in (
            ("thane", 1, 0),
            ("slayer", 0, 0),
            ("slayer", 1, 1),
        ):
            with self.assertRaises(ValueError):
                verify.actor("high", branch, verify.Control(15, reck, avatar))

    def test_no_invented_stack_counts_and_no_free_execute(self):
        for h in cd.HEALTH:
            control = verify.Control(h, 1, 0)
            report = fixture("low", control)
            row = verify.reference(report, "low", "slayer", control)
            self.assertAlmostEqual(row["simc_execute_cost"], 30)
            self.assertAlmostEqual(row["simc_execute_cost_with_warmup"], 30)
            self.assertAlmostEqual(
                row["simc_sd_per_s"], (31 if h == 100 else 19) / cd.SECONDS
            )
            self.assertAlmostEqual(row["simc_sd_refresh_per_s"], 4 / cd.SECONDS)
            self.assertAlmostEqual(row["simc_sd_uptime"], 0.06)
            self.assertNotIn("simc_sd_consumed_per_s", row)
            self.assertNotIn("simc_sd_tries_per_s", row)
            player = report["sim"]["players"][0]
            player["buffs"][-1]["spell"] = 29725
            with self.assertRaises(ValueError):
                verify.reference(report, "low", "slayer", control)
        control = verify.Control(100, 1, 0)
        report = fixture("low", control)
        report["sim"]["players"][0]["buffs"][-1]["start_count"] = 25
        with self.assertRaises(ValueError):
            verify.reference(report, "low", "slayer", control)

    def test_reject_bad_forecasts_before_native(self):
        self.folder.mkdir()
        write(self.folder / "sudden-abandon-15.csv", forecasts(15))
        path = self.folder / "sudden-abandon-100.csv"
        rows = forecasts(100)
        write(path, rows)
        frozen = measure.predictions(self.folder)
        self.assertEqual(len(frozen), 4)
        self.assertEqual(
            float(frozen[100, "low", "slayer", 1, 0]["execute_per_s"]), 0.024
        )
        for change in (
            dict(heroes=1),
            dict(branch="thane"),
            dict(recklessness=0),
            dict(avatar=1),
            dict(execute_phase=1),
            dict(sd_consumed_per_s=0.02),
            dict(sd_per_s=0.022),
            dict(sd_tries_per_s=0.01),
            dict(sd_uptime=1.1),
            dict(execute_spend=0, spent=8, generated=8),
            dict(activation_rage_per_s=0),
            dict(bloodbath_ticks_per_s=0.03),
        ):
            write(path, [dict(rows[0], **change), rows[1]])
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        write(path, rows[:1])
        with patch.object(base, "verify_binary") as native:
            with self.assertRaises(ValueError):
                list(measure.compare(self.folder, "unused"))
            native.assert_not_called()

    def test_four_frozen_actors_and_audit_of_rehashed_references(self):
        commands = []
        reports = {
            verify.actor(p, "slayer", verify.Control(h, 1, 0)): fixture(
                p, verify.Control(h, 1, 0)
            )
            for h in cd.HEALTH
            for p in base.PROFILES
        }

        def native(binary, text, n, seconds):
            self.assertEqual((binary, n, seconds), ("simc", 300, 1260))
            return reports.pop(text)

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(command[2].name, "measure_fury_sudden_abandon.py")
                with patch.object(base, "native", side_effect=native), patch.object(
                    base, "verify_binary"
                ) as pin:
                    write(path, list(measure.compare(self.folder, "simc")))
                    pin.assert_called_once_with("simc")
            return dict(
                file=path.name,
                seconds=0.1,
                max_rss_kib=100,
                sha256=sha256(path.read_bytes()).hexdigest(),
            )

        with patch.object(study, "measure", side_effect=fake):
            measure.run("model", self.folder, "simc")
        prefix = ["model", "5", "--abandon", "--sudden", "--slayer-only"]
        self.assertEqual(commands[:2], [prefix, [*prefix, "--execute"]])
        self.assertEqual(len(commands), 3)
        self.assertFalse(reports)
        _, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 4)
        for row in cases.values():
            self.assertGreater(row["simc_execute_per_s"], 0)
            self.assertGreater(row["execute_per_s"], 0)
        path = self.folder / "sudden-abandon-reference.csv"
        data = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        self.assertEqual(data[0]["health_pct"], "100")
        for change in (
            dict(actor_sha256="changed"),
            dict(simc_sd_uptime=0),
            dict(simc_sd_per_s=20 / cd.SECONDS),
            dict(simc_sd_refresh_per_s=32 / cd.SECONDS),
            dict(simc_execute_cost=25),
            dict(simc_execute_cost_with_warmup=45),
            dict(simc_activation_received_with_warmup=1),
            dict(simc_bloodbath_ticks_per_s=0.25),
            dict(simc_spent=0.2),
            dict(error_pct=1),
        ):
            write(path, [dict(data[0], **change), *data[1:]])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
