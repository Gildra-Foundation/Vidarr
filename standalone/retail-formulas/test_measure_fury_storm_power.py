"""Offline checks for paired Burst of Power builds with Avatar of the Storm."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_cooldowns as study
import measure_fury_power as power
import measure_fury_storm_power as measure
import verify_fury_avatar_storm_full as full
import verify_fury_rotation as base
import verify_fury_storm_power as verify
from test_check_rotation_report import write
from test_measure_fury_avatar_storm import fixture as storm_fixture, full_forecasts
from test_verify_fury_power import fixture as power_fixture


def forecasts(health):
    for row in full_forecasts(health):
        if not row["avatar_of_the_storm"]:
            continue
        yield dict(row, burst_of_power=0, **dict.fromkeys(sorted(power.POWER), 0))

        # The synthetic actor has 1/3 of Blast and 1/4 of other parents
        # inside Avatar. Compute directly from the two conditional laws.
        def rate(blasts, others, chance):
            return 0.15 * chance * others + blasts * (
                0.15 * (1 - chance) + 0.2775 * chance
            )

        b = row["blast_per_s"]
        other = row["tc_per_s"] + row["rb_per_s"] + row.get("execute_per_s", 0)
        procs = rate(2 * b / 3, 0.75 * other, 0.325) + rate(b / 3, 0.25 * other, 0.4225)
        consumed = 2 * procs - 0.004
        yield dict(
            row,
            burst_of_power=1,
            power_procs_per_s=procs,
            power_consumed_per_s=consumed,
            power_wasted_per_s=0.004,
            power_expired_per_s=0,
            power_uptime=0.08,
            power_rage_per_s=2 * consumed,
        )


def fixture(profile, control):
    report = storm_fixture(profile, control, clip=True)
    if control.burst_of_power:
        additions = power_fixture(profile, control)["sim"]["players"][0]
        for table in ("buffs", "gains"):
            report["sim"]["players"][0][table].extend(
                item for item in additions[table] if item["name"] == "burst_of_power"
            )
    return report


class StormPower(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_native_actor_and_talent_delta(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def bits(text):
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        # Entry 117404 at bit 342 in Flashing Skies moves by 5 bits
        # for manual Avatar and 3 for Avatar of the Storm.
        original = bits(full.TALENTS[0, 1])[:428]
        self.assertEqual(original[350], "0")
        self.assertEqual(
            bits(verify.TALENTS[1]), original[:350] + "1100" + original[351:] + "0"
        )
        for h in study.cd.HEALTH:
            ordinary = full.actor("low", "thane", full.Control(h, 0, 1))
            for branch, active in verify.MODES:
                ctl = verify.Control(h, active)
                self.assertEqual(
                    verify.actor("low", branch, ctl),
                    ordinary.replace("117402:1", "117402:1" + "/117404:1" * active),
                )
        with self.assertRaises(ValueError):
            verify.actor("high", "thane", verify.Control(100, 2))

    def test_reject_marginal_or_single_power_law_before_external_calls(self):
        self.folder.mkdir()
        write(self.folder / "storm-power-100.csv", list(forecasts(100)))
        path = self.folder / "storm-power-15.csv"
        rows = list(forecasts(15))
        row = rows[-1]
        changes = [
            dict(capacitance=1),
            dict(storm_surge=1),
            dict(avatar_of_the_storm=0),
            dict(improved_raging_blow=0),
            dict(wrath_and_fury=0),
            dict(avatar_uptime=0.5),
            dict(power_wasted_per_s=0.03),
            dict(power_rage_per_s=row["power_consumed_per_s"]),
        ]
        for chance in (0, 0.325, 0.4225, 0.325 + 0.0975 * row["avatar_uptime"]):
            wrong = (
                0.15 * row["lightning_per_s"] - 0.15**2 * chance * row["blast_per_s"]
            )
            changes.append(
                dict(
                    power_procs_per_s=wrong,
                    power_wasted_per_s=2 * wrong - row["power_consumed_per_s"],
                )
            )
        for change in changes:
            write(path, [*rows[:-1], dict(row, **change)])
            with self.subTest(change=change), patch.object(
                base, "verify_binary"
            ) as native:
                with self.assertRaises(ValueError):
                    list(measure.compare(self.folder, "unused"))
                native.assert_not_called()

    def test_paired_forecasts_and_audit(self):
        reports = {
            verify.actor(p, b, verify.Control(h, s)): fixture(p, verify.Control(h, s))
            for h in study.cd.HEALTH
            for p in base.PROFILES
            for b, s in verify.MODES
        }
        commands = []

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, list(forecasts(15 if "--execute" in command else 100)))
            else:
                self.assertEqual(command[2].name, "measure_fury_storm_power.py")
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
            [
                ["model", "5", "--storm-power"],
                ["model", "5", "--storm-power", "--execute"],
            ],
        )
        self.assertFalse(reports)
        records, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 8)
        self.assertEqual(len(list(measure.gains(cases))), 4)
        with redirect_stdout(io.StringIO()) as out:
            measure.show(records, cases)
        self.assertIn("Avatar of the Storm", out.getvalue())
        ctl = verify.Control(15, 1)
        values = verify.reference(fixture("low", ctl), "low", "thane", ctl)
        for field in (
            "simc_power_overflow_events_per_s",
            "simc_power_rage_per_s_with_warmup",
            "simc_avatar_procs_per_s",
            "simc_blast_from_avatar_per_s",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                measure.SERIES.check(
                    {**values, field: 0}, "thane", ctl, "corrupt", reference=True
                )


if __name__ == "__main__":
    unittest.main()
