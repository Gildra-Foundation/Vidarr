"""Synthetic Thane controls. No executable files are used."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_burst_passives as measure
import measure_fury_cooldowns as study
import measure_fury_passives as passives
import verify_fury_burst_passives as verify
import verify_fury_rotation as base
import verify_fury_snap as snap
from test_check_rotation_report import write
from test_measure_fury_snap import forecasts as snap_forecasts
from test_verify_fury_snap import fixture


def forecasts(health):
    result = []
    for base_row in snap_forecasts(health):
        if not base_row["flashing_skies"]:
            continue
        profile = base_row["profile"]
        # Arbitrary interior damage weight. It differs from elapsed uptime.
        factor = 0.7 * passives.bolt_factor(profile) + 0.3 * passives.bolt_factor(
            profile, True
        )
        for _, strength, conductivity in verify.MODES:
            row = dict(
                base_row, strength_of_the_mountain=strength, conductivity=conductivity
            )
            if strength:
                for ability in ("bt", "bloodbath", "rampage"):
                    row[ability + "_dps"] *= 1.25
            if conductivity:
                row["lightning_dps"] = round(row["lightning_dps"] * factor, 6)
            row["dps"] = sum(
                value for key, value in row.items() if key.endswith("_dps")
            )
            result.append(row)
    return result


class BurstPassives(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_selected_nodes_keep_cooldowns_and_replacements(self):
        def bits(text):
            alphabet = (
                "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
            )
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        for health in study.cd.HEALTH:
            ordinary = snap.actor("high", "thane", snap.Control(health, 0, 1))
            for branch, strength, conductivity in verify.MODES:
                ctl = verify.Control(health, strength, conductivity)
                expected = ordinary.replace(
                    "117394:1",
                    "117394:1" + "/117405:1" * strength + "/136069:1" * conductivity,
                )
                self.assertEqual(verify.actor("high", branch, ctl), expected)
                # Full nodes 109810 and 94808 in M70, replacing rightmost first.
                target = bits(snap.TALENTS[0, 1])[:431]
                for i, selected in ((405, conductivity), (354, strength)):
                    self.assertEqual(target[i], "0")
                    if selected:
                        target = target[:i] + "1100" + target[i + 1 :]
                self.assertEqual(
                    bits(ctl.talents), target.ljust((len(target) + 5) // 6 * 6, "0")
                )
                report = fixture("high", ctl)
                report["sim"]["players"][0]["talents"] = snap.TALENTS[0, 1]
                if strength or conductivity:
                    with self.assertRaises(ValueError):
                        verify.reference(report, "high", branch, ctl)

    def test_conditional_bolt_bounds_and_direct_damage(self):
        self.folder.mkdir()
        write(self.folder / "burst-passives-100.csv", forecasts(100))
        write(self.folder / "burst-passives-15.csv", forecasts(15))
        self.assertEqual(len(measure.predictions(self.folder)), 16)
        for profile in base.PROFILES:
            race, stats, _ = base.PROFILES[profile]
            bonus = (0.25 + stats[1] / 4600) * (1.04 if race == "dwarf" else 1)
            self.assertAlmostEqual(
                passives.bolt_factor(profile, True),
                1.1 * (1 + 1.1 * bonus) / (1 + bonus),
            )
        for change in (
            dict(snap_induction=1),
            dict(avatar=0),
            dict(bloodbath_dot_dps=37.5),
            dict(bloodbath_dps=70),
            dict(bt_dps=105),
            dict(rampage_dps=100),
            dict(lightning_dps=120 * passives.bolt_factor("low")),
            dict(lightning_dps=120 * passives.bolt_factor("low", True)),
            dict(lightning_dps=120 * 1.126),
        ):
            rows = forecasts(15)
            row = rows[3]
            row.update(change)
            row["dps"] = sum(
                value for key, value in row.items() if key.endswith("_dps")
            )
            write(self.folder / "burst-passives-15.csv", rows)
            with self.subTest(change=change), patch.object(base, "native") as native:
                with self.assertRaises(ValueError):
                    list(measure.compare(self.folder, "unused"))
                native.assert_not_called()

    def test_freeze_both_phases_and_audit_joint_changes(self):
        commands = []
        reports = {
            verify.actor(p, b, verify.Control(h, s, c)): fixture(
                p, verify.Control(h, s, c)
            )
            for h in study.cd.HEALTH
            for p in base.PROFILES
            for b, s, c in verify.MODES
        }

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(command[2].name, "measure_fury_burst_passives.py")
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
            [
                ["model", "5", "--burst-passives"],
                ["model", "5", "--burst-passives", "--execute"],
            ],
        )
        self.assertFalse(reports)
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 16)
        self.assertEqual(measure.rate_drift(cases, False)[0], 0)
        self.assertEqual(measure.rate_drift(cases, True)[0], 0)
        self.assertEqual(len(list(measure.gains(cases))), 20)
        components = list(measure.component_gains(cases))
        self.assertEqual(len(components), 20)
        for _, profile, name, model, reference in components:
            if name == "lightning":
                self.assertGreater(model, 100 * (passives.bolt_factor(profile) - 1))
                self.assertLess(model, 100 * (passives.bolt_factor(profile, True) - 1))
            else:
                self.assertEqual(model, 0 if name == "bloodbath_dot" else 25)
            self.assertEqual(reference, 0)
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("bloodbath_dot", out.getvalue())
        (self.folder / "burst-passives-reference.csv").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
