"""Audit synthetic paired talent controls and corruption without executing binaries."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_snap as measure
import measure_fury_cooldowns as study
import verify_fury_snap as verify
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_abandon import forecasts as abandon
from test_measure_fury_blast import forecasts as blast
from test_measure_fury_sudden import read
from test_verify_fury_snap import fixture


def forecasts(health):
    result = []
    controls = {r["profile"]: r for r in abandon(health) if r["avatar"]}
    for row in blast(health):
        if not row["thunder_blast"] or row["flashing_skies"]:
            continue
        cd = controls[row["profile"]]
        for _, snap, flash in verify.MODES:
            grants = (
                0.35 * (row["bt_per_s"] + cd["bloodbath_per_s"])
                + snap * cd["recklessness_per_s"]
            )
            rate = grants - row["blast_expired_per_s"] - row["blast_wasted_per_s"]
            bolts = (0.36 + flash) * rate
            other = (
                row["rb_per_s"]
                + row["tc_per_s"]
                + row.get("execute_per_s", 0)
                + cd["crushing_blow_per_s"]
            )
            combined = cd | row
            combined.update(
                snap_induction=snap,
                flashing_skies=flash,
                blast_per_s=rate,
                blast_granted_per_s=grants,
                blast_lightning_per_s=bolts,
                lightning_per_s=0.36 * other + bolts,
                lightning_dps=row["lightning_dps"] + 10 * snap + 20 * flash,
                dps=row["dps"] + 180 + 10 * snap + 20 * flash,
            )
            result.append(combined)
    return result


class SnapStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_require_complete_balanced_forecasts(self):
        self.folder.mkdir()
        write(self.folder / "snap-100.csv", forecasts(100))
        for change in (
            dict(heroes=0),
            dict(recklessness=0),
            dict(avatar=0),
            dict(thunder_blast=0),
            dict(flashing_skies=1),
            dict(execute_phase=0),
            dict(generated=0.3),
            dict(blast_granted_per_s=0.042, blast_expired_per_s=0),
            dict(bloodbath_per_s=0.04, bloodbath_ticks_per_s=0.08),
            dict(bloodbath_dot_dps=31),
            dict(crushing_blow_per_s=0.05, lightning_per_s=0.4),
            dict(blast_lightning_per_s=0.05),
            dict(activation_rage_per_s=0.3),
        ):
            rows = forecasts(15)
            rows[1].update(change)
            write(self.folder / "snap-15.csv", rows)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        write(self.folder / "snap-15.csv", forecasts(15)[:-1])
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
            for h in study.cd.HEALTH
            for p in base.PROFILES
            for b, r, a in verify.MODES
        }

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(command[2].name, "measure_fury_snap.py")
                self.assertEqual(
                    command[-4:], ["--reference", self.folder, "--simc", "simc"]
                )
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
            [["model", "5", "--snap"], ["model", "5", "--snap", "--execute"]],
        )
        self.assertFalse(reports)

    def test_two_forecasts_before_external_controls(self):
        self.bundle()
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 12)
        self.assertEqual(cases[100, "low", "thane", 0, 0]["simc_execute_dps"], 0)
        self.assertGreater(cases[15, "high", "thane", 1, 0]["simc_execute_dps"], 0)
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("Flashing Skies относительно Snap Induction", out.getvalue())
        (self.folder / "snap-15.csv").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            measure.audit(self.folder)

    def test_match_profiles_phases_and_denominators(self):
        cases = {}
        for health in study.cd.HEALTH:
            for profile in base.PROFILES:
                scale = health * (2 if profile == "high" else 1)
                for branch, snap, flash in verify.MODES:
                    cases[health, profile, branch, snap, flash] = dict(
                        dps=scale * (1 + snap + 2 * flash),
                        simc_dps=scale * (1 + 3 * snap + 2 * flash),
                    )
        results = list(measure.gains(cases))
        self.assertEqual(len(results), 12)
        expected = {
            "Snap Induction": (100, 300),
            "Flashing Skies": (200, 200),
            "Flashing Skies относительно Snap Induction": (50, -25),
        }
        for health, profile, name, model, reference in results:
            self.assertEqual((model, reference), expected[name])

    def test_rehashed_control_cannot_change_individual_sources(self):
        self.bundle()
        path = self.folder / "snap-reference.csv"
        data = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        for change in (
            dict(health_pct=100),
            dict(actor_sha256="wrong"),
            dict(simc_blast_starts_per_s=0.1),
            dict(simc_blast_forced_lightning_per_s=0),
            dict(simc_blast_random_lightning_per_s=0),
            dict(simc_blast_from_snap_per_s=0.01),
            dict(simc_blast_from_bloodthirst_and_bloodbath_per_s=0.1),
            dict(simc_bloodbath_dot_dps=0),
            dict(simc_bloodbath_ticks_per_s=1),
            dict(simc_thunder_blast_rage_per_cast_with_warmup=16),
            dict(simc_lightning_strike_crushing_blow_dps=0.3),
            dict(simc_lightning_strike_crushing_blow_per_s=0.2),
            dict(simc_avatar_uptime=0.3),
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
