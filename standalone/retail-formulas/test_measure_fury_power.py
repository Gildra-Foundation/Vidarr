"""Offline forecast and audit tests using synthetic Thane pairs."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_cooldowns as study
import measure_fury_power as measure
import verify_fury_power as power
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_blast import forecasts as ordinary
from test_verify_fury_power import fixture


def forecasts(health):
    for row in ordinary(health):
        if not row["flashing_skies"]:
            continue
        yield dict(row, burst_of_power=0, **dict.fromkeys(sorted(measure.POWER), 0))
        single = row["rb_per_s"] + row["tc_per_s"] + row.get("execute_per_s", 0)
        procs = (
            0.325 * single * 0.15 + (0.675 * 0.15 + 0.325 * 0.2775) * row["blast_per_s"]
        )
        consumed = 2 * procs - 0.005
        yield dict(
            row,
            burst_of_power=1,
            power_procs_per_s=procs,
            power_consumed_per_s=consumed,
            power_wasted_per_s=0.004,
            power_expired_per_s=0.001,
            power_uptime=0.08,
            power_rage_per_s=2 * consumed,
        )


class PowerStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_validate_pairs_before_native(self):
        self.folder.mkdir()
        write(self.folder / "power-100.csv", list(forecasts(100)))
        path = self.folder / "power-15.csv"
        rows = list(forecasts(15))
        write(path, rows)
        self.assertEqual(len(measure.predictions(self.folder)), 8)
        row = rows[-1]
        duplicate = 0.15 * row["lightning_per_s"]
        for change in (
            dict(thunder_blast=0),
            dict(flashing_skies=0),
            dict(burst_of_power=0),
            dict(
                power_procs_per_s=duplicate,
                power_wasted_per_s=2 * duplicate - row["power_consumed_per_s"] - 0.001,
            ),
            dict(power_expired_per_s=0),
            dict(power_rage_per_s=row["power_consumed_per_s"]),
            dict(power_uptime=0.99),
        ):
            write(path, [*rows[:-1], dict(row, **change)])
            with self.subTest(change=change), patch.object(
                base, "verify_binary"
            ) as native:
                with self.assertRaises(ValueError):
                    list(measure.compare(self.folder, "unused"))
                native.assert_not_called()

    def test_freeze_both_phases_and_audit(self):
        reports = {
            power.actor(p, b, power.Control(h, s)): fixture(p, power.Control(h, s))
            for h in study.cd.HEALTH
            for p in base.PROFILES
            for b, s in power.MODES
        }
        commands = []

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, list(forecasts(15 if "--execute" in command else 100)))
            else:
                self.assertEqual(command[2].name, "measure_fury_power.py")
                with patch.object(base, "verify_binary"), patch.object(
                    base,
                    "native",
                    side_effect=lambda binary, actor, n, seconds: reports.pop(actor),
                ):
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
            [["model", "5", "--power"], ["model", "5", "--power", "--execute"]],
        )
        self.assertFalse(reports)
        _, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 8)
        self.assertEqual(len(list(measure.gains(cases))), 4)
        sample = cases[100, "low", "thane", 1]
        for field in (
            "simc_power_overflow_events_per_s",
            "simc_power_rage_per_s_with_warmup",
            "simc_power_expired_upper_per_s",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                measure.check_reference({**sample, field: 0}, "corrupt")
        (self.folder / "power-15.csv").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
