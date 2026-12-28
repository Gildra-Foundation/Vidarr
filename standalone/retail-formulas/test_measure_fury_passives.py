"""Artificial Thane quartets. The tests need neither Rust nor SimC."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_cooldowns as study
import measure_fury_passives as measure
import verify_fury_blast as blast
import verify_fury_passives as verify
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_blast import forecasts as blast_forecasts
from test_verify_fury_blast import fixture


def forecasts(health):
    result = []
    for base_row in blast_forecasts(health):
        if not base_row["flashing_skies"]:
            continue
        for branch, strength, conductivity in verify.MODES:
            row = dict(
                base_row, strength_of_the_mountain=strength, conductivity=conductivity
            )
            if strength:
                row["bt_dps"] *= 1.25
                row["rampage_dps"] *= 1.25
            if conductivity:
                row["lightning_dps"] = round(
                    row["lightning_dps"] * measure.bolt_factor(row["profile"]), 6
                )
            row["dps"] = sum(
                value for key, value in row.items() if key.endswith("_dps")
            )
            result.append(row)
    return result


class PassiveControls(unittest.TestCase):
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
            ordinary = blast.actor("high", "thane", blast.Control(health, 1, 1))
            for branch, strength, conductivity in verify.MODES:
                ctl = verify.Control(health, strength, conductivity)
                expected = ordinary.replace(
                    "117394:1",
                    "117394:1" + "/117405:1" * strength + "/136069:1" * conductivity,
                )
                self.assertEqual(verify.actor("high", branch, ctl), expected)
                # Full nodes 109810 and 94808 at offsets 394 and 343 of
                # M70's Flashing Skies export, replacing rightmost first.
                target = bits(blast.TALENTS[1, 1])
                for i, selected in ((394, conductivity), (343, strength)):
                    self.assertEqual(target[i], "0")
                    if selected:
                        target = target[:i] + "1100" + target[i + 1 :]
                self.assertEqual(
                    bits(ctl.talents), target.ljust((len(target) + 5) // 6 * 6, "0")
                )
        for branch, ctl in (
            ("slayer", verify.Control(15, 1, 0)),
            ("thane", verify.Control(100, 2, 0)),
        ):
            with self.assertRaises(ValueError):
                verify.actor("low", branch, ctl)

    def test_stationary_graph_and_damage_laws_before_verification(self):
        self.folder.mkdir()
        write(self.folder / "passives-100.csv", forecasts(100))
        write(self.folder / "passives-15.csv", forecasts(15))
        self.assertEqual(len(measure.predictions(self.folder)), 16)
        self.assertAlmostEqual(
            measure.bolt_factor("low"),
            1.1 * (1 + 1.1 * (0.05 + 600 / 4600)) / (1.05 + 600 / 4600),
        )
        self.assertGreater(measure.bolt_factor("high"), measure.bolt_factor("low"))
        for change in (
            dict(heroes=0),
            dict(thunder_blast=0),
            dict(flashing_skies=0),
            dict(states=21),
            dict(generated=12.01, wasted=0.17),
            dict(enrage=0.52),
            dict(rb_per_s=0.12, tc_per_s=0.08),
            dict(rampage_dps=124, bt_dps=132.25),
            dict(auto_dps=102, rb_dps=98),
        ):
            rows = forecasts(15)
            rows[3].update(change)
            write(self.folder / "passives-15.csv", rows)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        # Merely multiplying all Lightning damage by 1.10 leaves the
        # component sum valid but omits the second multiplier on crits.
        rows = forecasts(15)
        row = rows[2]
        row.update(dps=row["dps"] - row["lightning_dps"] + 110, lightning_dps=110)
        write(self.folder / "passives-15.csv", rows)
        with patch.object(base, "native") as native:
            with self.assertRaisesRegex(ValueError, "multiplier for lightning_dps"):
                list(measure.compare(self.folder, "unused"))
            native.assert_not_called()

    def test_frozen_quartets_and_rate_drift(self):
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
                self.assertEqual(command[2].name, "measure_fury_passives.py")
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
            [["model", "5", "--passives"], ["model", "5", "--passives", "--execute"]],
        )
        self.assertFalse(reports)
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 16)
        self.assertEqual(measure.rate_drift(cases, False)[0], 0)
        self.assertEqual(measure.rate_drift(cases, True)[0], 0)
        key = 15, "high", "thane", 1, 1
        cases[key]["simc_bloodthirst_per_s"] += 0.1
        change, field, where = measure.rate_drift(cases, True)
        self.assertAlmostEqual(change, 0.1)
        self.assertEqual((field, where), ("simc_bloodthirst_per_s", key))
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("simc_bloodthirst_per_s", out.getvalue())
        (self.folder / "passives-15.csv").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)

    def test_joint_and_conditional_gains(self):
        cases = {}
        for health in study.cd.HEALTH:
            for profile in base.PROFILES:
                scale = health * (1 if profile == "low" else 3)
                for branch, strength, conductivity in verify.MODES:
                    cases[health, profile, branch, strength, conductivity] = dict(
                        dps=scale * (1 + strength + 3 * conductivity),
                        simc_dps=scale * (1 + 3 * strength + conductivity),
                    )
        changes = list(measure.gains(cases))
        self.assertEqual(len(changes), 20)
        self.assertEqual(
            [(pred, obs) for _, _, _, pred, obs in changes],
            [(100, 300), (300, 100), (400, 400), (25, 150), (150, 25)] * 4,
        )


if __name__ == "__main__":
    unittest.main()
