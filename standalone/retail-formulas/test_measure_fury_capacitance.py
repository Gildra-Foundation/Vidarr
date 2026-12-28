"""Artificial Avatar controls, including clipped and complete final buffs."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_capacitance as measure
import measure_fury_cooldowns as study
import verify_fury_capacitance as verify
import verify_fury_rotation as base
import verify_fury_surge as surge
from test_check_rotation_report import write
from test_measure_fury_sudden import read
from test_measure_fury_surge import forecasts as surge_forecasts
from test_verify_fury_snap import fixture as snap_fixture


def forecasts(health):
    result = []
    for row in surge_forecasts(health):
        if not row["storm_surge"]:
            continue
        for enabled in (0, 1):
            bolts = row["blast_lightning_per_s"]
            if enabled:
                bolts = (0.325 + row["flashing_skies"]) * row[
                    "blast_per_s"
                ] + 0.0975 / 91
            result.append(
                dict(
                    row,
                    blast_lightning_per_s=bolts,
                    lightning_per_s=row["lightning_per_s"]
                    - row["blast_lightning_per_s"]
                    + bolts,
                    avatar_per_s=round(1 / 91, 9),
                    avatar_uptime=round((20 + 2 * enabled) / 91, 9),
                    recklessness_uptime=round(12 / 91, 9),
                    overlap=round(12 / 91, 9),
                    capacitance=enabled,
                    avatar_extensions_per_s=round(enabled / 91, 12),
                    tc_dps=row["tc_dps"] + enabled * 4,
                    dps=row["dps"] + enabled * 4,
                )
            )
    return result


def fixture(profile, control, clip=False):
    report = snap_fixture(profile, control)
    player = report["sim"]["players"][0]
    avatar = next(b for b in player["buffs"] if b["name"] == "avatar")
    seconds = 20 + 2 * control.capacitance
    # One extension per activation and optionally one second lost at
    # the fixed time boundary. M70's duration mean also includes warmup.
    timeline = [0.5] + [1] * (seconds - 1) + [0.5] + [0] * (89 - seconds)
    bins = timeline * 14 + [0]
    if clip:
        offset = 90 - seconds + 1
        bins = timeline * 13 + [0] * offset + [1] * (seconds - 1) + [0]
        # Shift the paired Recklessness cast too. Its 12 s still fit.
        reck = next(b for b in player["buffs"] if b["name"] == "recklessness")
        reck["stack_uptime"]["data"][-91:] = (
            [0] * offset + [1] * 12 + [0] * (91 - offset - 12)
        )
    avatar.update(
        expire_count=14 - int(clip),
        duration=20.25,
        uptime=100 * sum(bins) / study.cd.SECONDS,
        stack_uptime={"data": bins},
    )
    return report


class Capacitance(unittest.TestCase):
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
            for branch, choice, enabled in verify.MODES:
                ctl = verify.Control(health, choice, enabled)
                prior = surge.Control(health, choice, 1)
                text = surge.actor("low", branch, prior)
                self.assertEqual(
                    verify.actor("low", branch, ctl),
                    text.replace("136070:1", "136070:1" + "/136068:1" * enabled),
                )
                # Full node 109809 at bit 404 in M70, before Storm Surge.
                target = bits(prior.talents)[:434]
                self.assertEqual(target[404], "0")
                if enabled:
                    target = target[:404] + "1100" + target[405:]
                self.assertEqual(
                    bits(ctl.talents), target.ljust((len(target) + 5) // 6 * 6, "0")
                )
                report = fixture("low", ctl)
                report["sim"]["players"][0]["talents"] = verify.Control(
                    health, choice, 1 - enabled
                ).talents
                with self.assertRaises(ValueError):
                    verify.reference(report, "low", branch, ctl)

    def test_extension_accounting_and_clip_bounds(self):
        for enabled in (0, 1):
            ctl = verify.Control(15, 1, enabled)
            for clipped in (False, True):
                row = verify.reference(
                    fixture("high", ctl, clipped), "high", "thane", ctl
                )
                measure.SERIES.check(row, "thane", ctl, "synthetic", reference=True)
                lower = row["simc_avatar_extensions_lower_per_s"] * study.cd.SECONDS
                upper = row["simc_avatar_extensions_upper_per_s"] * study.cd.SECONDS
                self.assertAlmostEqual(lower, (13.5 if clipped else 14) * enabled)
                self.assertAlmostEqual(upper, (24.5 if clipped else 14) * enabled)
                self.assertAlmostEqual(
                    row["simc_avatar_uptime"] * study.cd.SECONDS,
                    (20 + 2 * enabled) * 14 - int(clipped),
                )
                if enabled and clipped:
                    limited = verify.extension_bounds(
                        dict(row, simc_thunder_blast_per_s=16 / study.cd.SECONDS), ctl
                    )
                    self.assertAlmostEqual(
                        limited["simc_avatar_extensions_upper_per_s"]
                        * study.cd.SECONDS,
                        16,
                    )
                for change in (
                    dict(simc_avatar_expirations_per_s=12 / study.cd.SECONDS),
                    dict(simc_avatar_expirations_per_s=15 / study.cd.SECONDS),
                    dict(simc_avatar_uptime=0.1),
                    dict(simc_avatar_uptime=0.9),
                ):
                    with self.subTest(
                        enabled=enabled, change=change
                    ), self.assertRaises(ValueError):
                        verify.extension_bounds(dict(row, **change), ctl)
        bad = fixture("high", ctl)
        avatar = next(
            b for b in bad["sim"]["players"][0]["buffs"] if b["name"] == "avatar"
        )
        avatar["uptime"] = 100 * 20 / 90
        with self.assertRaisesRegex(ValueError, "timeline"):
            verify.reference(bad, "high", "thane", ctl)

    def test_require_enabled_clocks_before_measuring(self):
        self.folder.mkdir()
        write(self.folder / "capacitance-100.csv", forecasts(100))
        write(self.folder / "capacitance-15.csv", forecasts(15))
        self.assertEqual(len(measure.predictions(self.folder)), 16)
        for index, change in (
            (1, dict(storm_surge=0)),
            (1, dict(flashing_skies=1)),
            (1, dict(capacitance=0)),
            (1, dict(avatar_uptime=0.8)),
            (1, dict(recklessness_uptime=0.10)),
            (1, dict(overlap=0.10)),
            (1, dict(avatar_per_s=0.009)),
            (1, dict(thunder_wait_rounding=0.1)),
            (
                1,
                dict(
                    avatar_extensions_per_s=0.05, avatar_uptime=round(20 / 91 + 0.1, 9)
                ),
            ),
            # Internally consistent uptime and count, but inconsistent
            # with the probability of a bolt from Thunder Blast.
            (
                1,
                dict(
                    avatar_extensions_per_s=0.01, avatar_uptime=round(20 / 91 + 0.02, 9)
                ),
            ),
            (1, dict(avatar_extensions_per_s=-0.01)),
            (0, dict(avatar_extensions_per_s=0.000000000001)),
        ):
            rows = forecasts(15)
            rows[index].update(change)
            write(self.folder / "capacitance-15.csv", rows)
            with self.subTest(index=index, change=change), patch.object(
                base, "native"
            ) as native:
                with self.assertRaises(ValueError):
                    list(measure.compare(self.folder, "unused"))
                native.assert_not_called()

    def test_two_forecasts_and_audit(self):
        commands = []
        reports = {
            verify.actor(p, b, verify.Control(h, choice, cap)): fixture(
                p, verify.Control(h, choice, cap)
            )
            for h in study.cd.HEALTH
            for p in base.PROFILES
            for b, choice, cap in verify.MODES
        }

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(command[2].name, "measure_fury_capacitance.py")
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
                ["model", "5", "--capacitance"],
                ["model", "5", "--capacitance", "--execute"],
            ],
        )
        self.assertFalse(reports)
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 16)
        self.assertEqual(len(list(measure.gains(cases))), 8)
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("Flashing Skies + Capacitance", out.getvalue())
        path = self.folder / "capacitance-reference.csv"
        rows = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        for change in (
            dict(simc_avatar_extensions_lower_per_s=0),
            dict(simc_avatar_extensions_upper_per_s=0.03),
            dict(simc_avatar_expirations_per_s=0),
            dict(simc_overlap_upper=0.03),
            dict(simc_blast_from_snap_per_s=0),
            dict(simc_activation_received_with_warmup=0),
            dict(simc_thunder_blast_per_s=0.01),
        ):
            write(path, [rows[0], dict(rows[1], **change), *rows[2:]])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
