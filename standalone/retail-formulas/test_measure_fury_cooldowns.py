"""Audit synthetic cooldown predictions and simulated file corruption offline."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_cooldowns as measure
import verify_fury_rotation as base
import verify_fury_cooldowns as cd
from test_check_rotation_report import pair, write
from test_measure_fury_sudden import read
from test_verify_fury_cooldowns import fixture


def forecasts(health):
    result = []
    for profile in base.PROFILES:
        for branch, reck, avatar in cd.MODES:
            row, _ = pair(profile, branch, False, "Five", 5, execute=health == 15)
            row.update(
                recklessness=reck,
                avatar=avatar,
                recklessness_per_s=round(reck / 91, 8),
                avatar_per_s=round(avatar / 91, 8),
                recklessness_uptime=round(reck * 12 / 91, 8),
                avatar_uptime=round(avatar * 20 / 91, 8),
                overlap=round(reck * avatar * 12 / 91, 8),
            )
            result.append(row)
    return result


class CooldownAudit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "bundle"

    def test_validate_prediction_matrix(self):
        self.folder.mkdir()
        write(self.folder / measure.FILES[100], forecasts(100))
        for change in (
            dict(heroes=1),
            dict(branch="slayer"),
            dict(profile="high"),
            dict(execute_phase=0),
            dict(execute_dps=0),
            dict(slayer_per_s=1),
            dict(ww_dps=100),
            dict(recklessness="1.0"),
            dict(recklessness_per_s=0),
            dict(avatar=0),
            dict(avatar_per_s=0.02),
            dict(avatar_uptime=0.5),
            dict(overlap=0.22),
            dict(avatar_uptime="nan"),
            dict(refunded=0),
            dict(spent=0),
            dict(states=0),
            dict(residual=1e-8),
            dict(dps=100),
        ):
            rows = forecasts(15)
            rows[3].update(change)
            write(self.folder / measure.FILES[15], rows)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        write(self.folder / measure.FILES[15], forecasts(15)[:-1])
        with self.assertRaisesRegex(ValueError, "incomplete"), patch.object(
            base, "native"
        ) as native:
            list(measure.compare(self.folder, "unused"))
        native.assert_not_called()

    def bundle(self):
        commands = []
        reports = {
            cd.actor(p, b, cd.Control(h, r, a)): fixture(p, b, cd.Control(h, r, a))
            for h in cd.HEALTH
            for p in base.PROFILES
            for b, r, a in cd.MODES
        }

        def native(binary, text, n, seconds):
            self.assertEqual((binary, n, seconds), ("simc", 300, 1260))
            return reports.pop(text)

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(
                    command[-4:], ["--reference", self.folder, "--simc", "simc"]
                )
                with patch.object(base, "native", side_effect=native), patch.object(
                    base, "verify_binary"
                ) as pin:
                    write(
                        path, list(reversed(list(measure.compare(self.folder, "simc"))))
                    )
                    pin.assert_called_once_with("simc")
            return dict(
                file=path.name,
                seconds=0.1,
                max_rss_kib=100,
                sha256=sha256(path.read_bytes()).hexdigest(),
            )

        with patch.object(measure, "measure", side_effect=fake):
            measure.run("model", self.folder, "simc")
            with self.assertRaises(FileExistsError):
                measure.run("model", self.folder, "simc")
        self.assertEqual(len(commands), 3)
        self.assertEqual(commands[0], ["model", "5", "--cooldowns"])
        self.assertEqual(commands[1], ["model", "5", "--cooldowns", "--execute"])
        self.assertFalse(reports)

    def test_both_predictions_before_external_controls(self):
        self.bundle()
        result = measure.audit(self.folder)
        records, cases = result
        self.assertEqual(len(cases), 16)
        sample = cases[100, "low", "thane", 1, 1]
        self.assertEqual(sample["simc_execute_per_s"], 0)
        self.assertLess(sample["simc_overlap_lower"], sample["simc_overlap_upper"])
        output = io.StringIO()
        with redirect_stdout(output):
            measure.show(*result)
        self.assertIn("15% high slayer", output.getvalue())
        write(self.folder / measure.MANIFEST, records[::-1])
        with self.assertRaisesRegex(ValueError, "process order"):
            measure.audit(self.folder)
        write(self.folder / measure.MANIFEST, records)
        (self.folder / measure.FILES[100]).write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)

    def test_rehashed_control_damage_cost_and_clocks(self):
        self.bundle()
        path = self.folder / measure.REFERENCE
        data = read(path)
        manifest = self.folder / measure.MANIFEST
        records = read(manifest)
        for change in (
            dict(health_pct=100),
            dict(actor_sha256="wrong"),
            dict(n=3),
            dict(seed=1),
            dict(seconds=1200),
            dict(prediction_sha256="wrong"),
            dict(error_pct=0),
            dict(simc_execute_dps=0),
            dict(simc_execute_spend=0),
            dict(simc_spent=0),
            dict(simc_overlap_lower=0.4),
            dict(simc_overlap_upper=0),
            dict(simc_recklessness_per_s=0),
            dict(simc_recklessness_uptime=0.2),
            dict(simc_avatar_uptime=0),
            dict(simc_avatar_per_s=0.1),
            dict(simc_whirlwind_per_s=1),
            dict(simc_rampage_per_s=0),
        ):
            write(path, [dict(data[0], **change), *data[1:]])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
