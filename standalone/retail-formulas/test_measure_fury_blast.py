"""Both Thunder Blast phases and twelve controls, using synthetic data only."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_blast as measure
import measure_fury_cooldowns as study
import verify_fury_blast as verify
import verify_fury_rotation as base
from test_check_rotation_report import pair, write
from test_measure_fury_sudden import read
from test_verify_fury_blast import fixture


def forecasts(health):
    result = []
    for profile in base.PROFILES:
        for branch, active, flash in verify.MODES:
            row, _ = pair(profile, branch, True, "Five", 5, execute=health == 15)
            row = {k: v for k, v in row.items() if not k.startswith("executioner_")}
            rate = 0.03 * active
            bolts = (0.325 + flash) * rate
            row.update(
                thunder_blast=active,
                flashing_skies=flash,
                blast_per_s=rate,
                blast_dps=60 * active,
                blast_uptime=0.15 * active,
                blast_granted_per_s=0.035 * active,
                blast_wasted_per_s=0.002 * active,
                blast_expired_per_s=0.003 * active,
                blast_lightning_per_s=bolts,
                lightning_per_s=0.325
                * (row["rb_per_s"] + row["tc_per_s"] + row.get("execute_per_s", 0))
                + bolts,
                dps=row["dps"] + 60 * active,
            )
            result.append(row)
    return result


class BlastStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_gains_use_previous_talent_as_denominator_and_match_profile_and_health(
        self,
    ):
        cases = {}
        for health in verify.HEALTH:
            for profile in base.PROFILES:
                scale = health * (2 if profile == "high" else 1)
                for branch, active, flash in verify.MODES:
                    cases[health, profile, branch, active, flash] = dict(
                        dps=scale * (1 + active + flash),
                        simc_dps=scale * (1 + 3 * active + flash),
                    )
        result = list(measure.gains(cases))
        self.assertEqual(len(result), 8)
        for health, profile, name, model, reference in result:
            expected = (100.0, 300.0) if name == "Thunder Blast" else (50.0, 25.0)
            self.assertEqual((model, reference), expected)

    def test_require_complete_balanced_forecasts(self):
        self.folder.mkdir()
        write(self.folder / "blast-100.csv", forecasts(100))
        for change in (
            dict(heroes=0),
            dict(branch="slayer"),
            dict(thunder_blast=0),
            dict(flashing_skies=0),
            dict(execute_phase=0),
            dict(generated=0.3),
            dict(blast_per_s=0.02),
            dict(blast_granted_per_s=0.034, blast_wasted_per_s=0.001),
            dict(blast_expired_per_s=0.0),
            dict(blast_uptime=1.1),
            dict(blast_dps=61),
            dict(blast_lightning_per_s=0.325 * 0.03),
            dict(lightning_per_s=0.325 * 0.3),
        ):
            rows = forecasts(15)
            rows[2].update(change)
            write(self.folder / "blast-15.csv", rows)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        write(self.folder / "blast-15.csv", forecasts(15)[:-1])
        with patch.object(base, "native") as native:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                list(measure.compare(self.folder, "unused"))
            native.assert_not_called()

    def bundle(self):
        commands = []
        reports = {
            verify.actor(p, b, verify.Control(h, r, a)): fixture(
                p, verify.Control(h, r, a)
            )
            for h in verify.HEALTH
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
                self.assertEqual(command[2].name, "measure_fury_blast.py")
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
            [["model", "5", "--blast"], ["model", "5", "--blast", "--execute"]],
        )
        self.assertFalse(reports)

    def test_two_forecasts_before_reference_and_offline_audit(self):
        self.bundle()
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 12)
        self.assertEqual(cases[100, "low", "thane", 0, 0]["simc_execute_dps"], 0)
        self.assertGreater(cases[15, "high", "thane", 1, 1]["simc_execute_dps"], 0)
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("Flashing Skies", out.getvalue())
        with self.assertRaises(ValueError):
            study.audit(self.folder)
        (self.folder / "blast-15.csv").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)

    def test_rehashed_control_cannot_change_balance_and_phase(self):
        self.bundle()
        path = self.folder / "blast-reference.csv"
        data = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        for change in (
            dict(health_pct=100),
            dict(n=200),
            dict(seconds=1200),
            dict(actor_sha256="wrong"),
            dict(simc_blast_starts_per_s=0.1),
            dict(simc_blast_expire_events_per_s=0.15),
            dict(simc_blast_expired_upper_per_s=0.1),
            dict(simc_blast_wasted_per_s=0.2),
            dict(simc_thunder_blast_rage_per_cast_with_warmup=2),
            dict(simc_thunder_blast_dps=30),
            dict(simc_lightning_dps=0),
            dict(simc_lightning_strike_thunder_clap_dps=0.3),
            dict(simc_lightning_strike_thunder_blast_per_s=0.005),
            dict(simc_spent=0.3),
            dict(error_pct=1),
        ):
            write(path, [*data[:-1], dict(data[-1], **change)])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
