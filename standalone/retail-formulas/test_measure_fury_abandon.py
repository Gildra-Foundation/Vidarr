"""Both phase files and all twelve controls, using synthetic data only."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_abandon as measure
import measure_fury_cooldowns as study
import verify_fury_abandon as verify
import verify_fury_cooldowns as cd
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_cooldowns import forecasts as cooldowns
from test_measure_fury_sudden import read
from test_verify_fury_abandon import fixture


def forecasts(health):
    result = []
    for row in cooldowns(health):
        if not row["recklessness"]:
            continue
        row.update(
            bloodbath_per_s=0.02,
            crushing_blow_per_s=0.025,
            bloodbath_dps=70,
            crushing_blow_dps=80,
            bloodbath_dot_dps=30,
            bloodbath_ticks_per_s=0.04,
            activation_rage_per_s=round(50 / 91, 9),
            activation_waste_per_s=0.04,
            recklessness_per_s=round(1 / 91, 9),
            dps=row["dps"] + 180,
        )
        result.append(row)
    return result


class AbandonStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_require_complete_balanced_forecasts(self):
        self.folder.mkdir()
        write(self.folder / "abandon-100.csv", forecasts(100))
        for change in (
            dict(heroes=1),
            dict(avatar=1),
            dict(recklessness=0),
            dict(execute_phase=0),
            dict(activation_rage_per_s=0.8),
            dict(activation_waste_per_s=0.2),
            dict(generated=0.3),
            dict(bloodbath_per_s=0.1),
            dict(bloodbath_dot_dps=0),
            dict(crushing_blow_per_s=0),
            dict(crushing_blow_dps=90),
            dict(bloodbath_ticks_per_s=0.03),
        ):
            rows = forecasts(15)
            rows[0].update(change)
            write(self.folder / "abandon-15.csv", rows)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        write(self.folder / "abandon-15.csv", forecasts(15)[:-1])
        with patch.object(base, "native") as native:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                list(measure.compare(self.folder, "unused"))
            native.assert_not_called()

    def bundle(self):
        commands = []
        reports = {
            verify.actor(p, b, verify.Control(h, r, a)): fixture(
                p, b, verify.Control(h, r, a)
            )
            for h in cd.HEALTH
            for p in base.PROFILES
            for b, r, a in verify.MODES
        }

        def native(binary, text, n, seconds):
            self.assertEqual((binary, n, seconds), ("simc", 300, 1260))
            return reports.pop(text)

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(command[2].name, "measure_fury_abandon.py")
                self.assertEqual(
                    command[-4:], ["--reference", self.folder, "--simc", "simc"]
                )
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
            with self.assertRaises(FileExistsError):
                measure.run("model", self.folder, "simc")
        self.assertEqual(len(commands), 3)
        self.assertEqual(
            commands[:2],
            [["model", "5", "--abandon"], ["model", "5", "--abandon", "--execute"]],
        )
        self.assertFalse(reports)

    def test_two_forecasts_before_reference_and_offline_audit(self):
        self.bundle()
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 12)
        self.assertEqual(cases[100, "low", "slayer", 1, 0]["simc_execute_dps"], 0)
        self.assertGreater(cases[15, "high", "thane", 1, 1]["simc_execute_dps"], 0)
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("Тики Bloodbath", out.getvalue())
        with self.assertRaises(ValueError):
            study.audit(self.folder)
        (self.folder / "abandon-15.csv").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)

    def test_rehashed_control_cannot_change_balance_and_phase(self):
        self.bundle()
        path = self.folder / "abandon-reference.csv"
        data = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        for change in (
            dict(health_pct=15),
            dict(n=200),
            dict(seconds=1200),
            dict(actor_sha256="wrong"),
            dict(simc_bloodbath_ticks_per_s=0.15),
            dict(simc_bloodbath_per_s=0.001),
            dict(simc_crushing_blow_dps=30),
            dict(simc_bloodbath_dot_dps=0),
            dict(simc_rage_received_with_warmup=3000),
            dict(simc_activation_received_with_warmup=1),
            dict(simc_activation_waste_upper_per_s=0.3),
            dict(simc_end_rage=10),
            dict(simc_wasted=0.1),
            dict(simc_spent=0.3),
            dict(error_pct=1),
        ):
            write(path, [dict(data[0], **change), *data[1:]])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
