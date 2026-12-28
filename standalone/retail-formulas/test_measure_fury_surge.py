"""Artificial charged Thunder controls. No executable files are needed."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_cooldowns as study
import measure_fury_surge as measure
import verify_fury_rotation as base
import verify_fury_snap as snap
import verify_fury_surge as verify
from test_check_rotation_report import write
from test_measure_fury_snap import forecasts as snap_forecasts
from test_measure_fury_sudden import read
from test_verify_fury_snap import fixture


def forecasts(health):
    result = []
    for row in snap_forecasts(health):
        if not (row["snap_induction"] or row["flashing_skies"]):
            continue
        result.append(dict(row, storm_surge=0, thunder_wait_rounding=0.0))
        result.append(
            dict(
                row,
                storm_surge=1,
                thunder_wait_rounding=0.000123456789,
                idle=0.02,
                tc_per_s=row["tc_per_s"] + 0.015,
                lightning_per_s=row["lightning_per_s"] + 0.36 * 0.015,
                tc_dps=row["tc_dps"] + 5,
                lightning_dps=row["lightning_dps"] + 2,
                dps=row["dps"] + 7,
            )
        )
    return result


class StormSurge(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_hash_and_action_list(self):
        def bits(text):
            alphabet = (
                "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
            )
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        for health in study.cd.HEALTH:
            for branch, choice, surge in verify.MODES:
                ctl = verify.Control(health, choice, surge)
                prior = snap.Control(health, choice, 1 - choice)
                ordinary = snap.actor("low", branch, prior)
                entry = "118833:1" if choice else "117394:1"
                expected = ordinary.replace(entry, entry + "/136070:1" * surge)
                self.assertEqual(verify.actor("low", branch, ctl), expected)
                # Full node 109811 at bit 406. The prior hash has one pad bit.
                target = bits(prior.talents)[:431]
                self.assertEqual(target[406], "0")
                if surge:
                    target = target[:406] + "1100" + target[407:]
                self.assertEqual(
                    bits(ctl.talents), target.ljust((len(target) + 5) // 6 * 6, "0")
                )
                report = fixture("low", ctl)
                report["sim"]["players"][0]["talents"] = verify.Control(
                    health, choice, 1 - surge
                ).talents
                with self.assertRaises(ValueError):
                    verify.reference(report, "low", branch, ctl)
        for branch, ctl in (
            ("slayer", verify.Control(15, 1, 0)),
            ("thane", verify.Control(100, 2, 0)),
            ("thane", verify.Control(100, 0, 2)),
        ):
            with self.assertRaises(ValueError):
                verify.actor("high", branch, ctl)

    def test_choice_and_cooldown_bound_before_measurement(self):
        self.folder.mkdir()
        write(self.folder / "surge-100.csv", forecasts(100))
        write(self.folder / "surge-15.csv", forecasts(15))
        self.assertEqual(len(measure.predictions(self.folder)), 16)
        for change in (
            dict(heroes=0),
            dict(avatar=0),
            dict(storm_surge=0),
            dict(thunder_blast=0),
            dict(flashing_skies=1),
            dict(snap_induction=0),
            dict(bloodbath_dot_dps=0),
            dict(blast_granted_per_s=0.042),
            dict(activation_rage_per_s=0),
        ):
            rows = forecasts(15)
            rows[1].update(change)
            write(self.folder / "surge-15.csv", rows)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        # 0.235 shared casts/s can fit the low profile only with the
        # active-window acceleration. Keep the extra lightning balanced.
        rows = forecasts(15)
        for ix in (1, 0):
            row = rows[ix]
            rate = 0.235 - row["blast_per_s"]
            row["lightning_per_s"] += 0.36 * (rate - row["tc_per_s"])
            row["tc_per_s"] = rate
            write(self.folder / "surge-15.csv", rows)
            if ix:
                self.assertEqual(len(measure.predictions(self.folder)), 16)
        with patch.object(base, "native") as native:
            with self.assertRaisesRegex(ValueError, "shared cooldown"):
                list(measure.compare(self.folder, "unused"))
            native.assert_not_called()

    def test_rounding_is_part_of_idle_only_with_the_talent(self):
        self.folder.mkdir()
        write(self.folder / "surge-100.csv", forecasts(100))
        for index, value, valid in (
            (1, 0, True),
            (1, 0.020000009999, True),
            (1, 0.020000010001, False),
            (1, -0.000000000001, False),
            (0, 0.000000000001, False),
            (0, float("nan"), False),
        ):
            rows = forecasts(15)
            rows[index].update(idle=0.02, thunder_wait_rounding=value)
            write(self.folder / "surge-15.csv", rows)
            with self.subTest(value=value):
                if valid:
                    self.assertEqual(len(measure.predictions(self.folder)), 16)
                else:
                    with self.assertRaises(ValueError):
                        measure.predictions(self.folder)

    def test_gains_match_phase_profile_and_choice(self):
        cases = {}
        for health in study.cd.HEALTH:
            for profile in base.PROFILES:
                scale = health * (1 if profile == "low" else 3)
                for branch, choice, surge in verify.MODES:
                    cases[health, profile, branch, choice, surge] = dict(
                        dps=scale * (1 + choice + surge),
                        simc_dps=scale * (1 + 3 * choice + surge),
                    )
        changes = list(measure.gains(cases))
        self.assertEqual(len(changes), 8)
        for _, _, name, predicted, observed in changes:
            self.assertEqual(
                (predicted, observed),
                (50, 25) if name == "Snap Induction" else (100, 100),
            )

    def test_both_phases_precede_all_external_controls(self):
        commands = []
        reports = {
            verify.actor(p, b, verify.Control(h, choice, surge)): fixture(
                p, verify.Control(h, choice, surge)
            )
            for h in study.cd.HEALTH
            for p in base.PROFILES
            for b, choice, surge in verify.MODES
        }

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(command[2].name, "measure_fury_surge.py")
                with patch.object(
                    base,
                    "native",
                    side_effect=lambda binary, actor, n, seconds: reports.pop(actor),
                ), patch.object(base, "verify_binary"):
                    write(path, list(measure.compare(self.folder, "simc")))
            return dict(
                file=path.name,
                seconds=0.1,
                max_rss_kib=100,
                sha256=sha256(path.read_bytes()).hexdigest(),
            )

        with patch.object(study, "measure", side_effect=fake):
            measure.run("model", self.folder, "simc")
        self.assertEqual(
            commands[:2],
            [["model", "5", "--surge"], ["model", "5", "--surge", "--execute"]],
        )
        self.assertFalse(reports)
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 16)
        for key, row in cases.items():
            rate, direct = measure.thunder(row, True)
            self.assertAlmostEqual(rate * study.cd.SECONDS, 70 + 14 * key[3])
            self.assertAlmostEqual(direct * study.cd.SECONDS, 2400)
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("Flashing Skies + Storm Surge", out.getvalue())
        self.assertIn("0.123457 с на 1000 с", out.getvalue())
        path = self.folder / "surge-reference.csv"
        rows = read(path)
        rows[0]["storm_surge"] = "1"
        write(path, rows)
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
        write(manifest, records)
        with self.assertRaisesRegex(ValueError, "mismatch|invalid"):
            measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
