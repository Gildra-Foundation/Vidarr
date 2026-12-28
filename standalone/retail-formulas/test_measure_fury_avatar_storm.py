"""Artificial Avatar controls. No simulation binary or saved reports needed."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_avatar_storm as measure
import measure_fury_avatar_storm_full as full
import measure_fury_cooldowns as study
import verify_fury_avatar_storm as verify
import verify_fury_avatar_storm_full as verify_full
import verify_fury_blast as blast
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_blast import forecasts as blast_forecasts
from test_measure_fury_sudden import read
from test_verify_fury_blast import fixture as blast_fixture


def forecasts(health):
    result = []
    for row in blast_forecasts(health):
        if not row["flashing_skies"]:
            continue
        for enabled in (0, 1):
            # One third of Blast casts and one quarter of other parents
            # see Avatar. Neither frequency equals the marginal uptime.
            casts = row["blast_per_s"] + 0.02 * enabled
            regular = row["tc_per_s"] + row["rb_per_s"] + row.get("execute_per_s", 0)
            bolts = (1 + 0.325 + 0.0975 / 3) * casts
            procs = 0.10 * enabled * (0.325 * regular * 0.75 + 1.325 * casts * 2 / 3)
            result.append(
                dict(
                    row,
                    recklessness=0,
                    avatar=1,
                    storm_surge=0,
                    capacitance=0,
                    recklessness_per_s=0,
                    recklessness_uptime=0,
                    overlap=0,
                    thunder_wait_rounding=0,
                    avatar_extensions_per_s=0,
                    avatar_of_the_storm=enabled,
                    avatar_per_s=0.01,
                    avatar_procs_per_s=round(procs, 12),
                    avatar_uptime=round(0.20 + 4 * procs, 9),
                    blast_per_s=casts,
                    blast_granted_per_s=0.035 + 0.02 * enabled,
                    blast_lightning_per_s=round(bolts, 9),
                    lightning_per_s=round((0.325 + 0.0975 / 4) * regular + bolts, 8),
                    blast_dps=row["blast_dps"] + 5 * enabled,
                    dps=row["dps"] + 5 * enabled,
                )
            )
    return result


def full_forecasts(health):
    return [
        dict(row, improved_raging_blow=1, wrath_and_fury=1) for row in forecasts(health)
    ]


def fixture(profile, control, clip=False):
    report = blast_fixture(profile, control)
    player = report["sim"]["players"][0]
    buffs = {b["name"]: b for b in player["buffs"]}
    avatar = buffs["avatar"]
    active = control.avatar_of_the_storm
    if active:
        # Two simultaneous bolts activate Avatar. Only the first starts
        # it. Hard casts add 28 charges from 14 triggers. One of the two
        # existing overflow events wastes two charges rather than one.
        player["stats"].append(
            dict(
                name=verify.PROC, id=107574, num_executes={"mean": 2}, compound_amount=0
            )
        )
        buffs["thunder_blast"].update(start_count=42, overflow_total=3)
        action = next(s for s in player["stats"] if s["name"] == "thunder_blast")
        action["num_executes"]["mean"] += 27
        action["children"][0]["num_executes"]["mean"] += 27
        player["gains"][-1]["rage"].update(count=57, actual=552)
    bins = ([1] * 20 + [0] * 70) * 14
    if active:
        bins[40:48] = [1] * 8
    if clip:
        bins[-90:] = [0] * 71 + [1] * 19
    avatar.update(
        start_count=14 + active,
        expire_count=14 + active - int(clip),
        uptime=100 * sum(bins) / study.cd.SECONDS,
        stack_uptime={"data": bins},
    )
    return report


class AvatarStorm(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "avatar-storm"

    def test_hash_and_action_list(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def bits(text):
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        for health in study.cd.HEALTH:
            for branch, cap, active in verify.MODES:
                ctl = verify.Control(health, cap, active)
                text = verify.actor("low", branch, ctl)
                self.assertIn("112205:1", text)
                full_ctl = verify_full.Control(health, cap, active)
                for profile in base.PROFILES:
                    actor = verify.actor(profile, branch, ctl)
                    full_actor = verify_full.actor(profile, branch, full_ctl)
                    self.assertIn("/112259:1/", full_actor)
                    self.assertIn("/112255:1/", full_actor)
                    self.assertEqual(
                        full_actor.replace("/112259:1", "").replace("/112255:1", ""),
                        actor,
                    )
                    self.assertIn(
                        "spec_talents=112261:1/112265:1/112277:1/112268:1/"
                        "112299:2/112272:1/119112:1/112285:1\n",
                        actor,
                    )
                    # No changes to the common specialization loadout.
                    other = blast.actor(profile, branch, blast.Control(health, 1, 1))
                    self.assertIn("/112259:1/", other)
                    self.assertIn("/112255:1/", other)
                self.assertIn(
                    "hero_talents=117400:1/117413:1/117389:1/117382:1/117394:1"
                    + "/117402:1" * active
                    + "\n",
                    text,
                )
                self.assertNotIn("112281:", text)
                self.assertNotIn("119139:", text)
                self.assertIn(
                    "actions=auto_attack,sync_weapons=1\nactions+=/avatar\n", text
                )
                self.assertNotIn(verify.PROC, text)
                self.assertEqual("actions+=/execute" in text, health == 15)
                # M70 choice node 90415, then full hero node 94805 (117402).
                source = bits(blast.TALENTS[1, 1])[:420]
                changed = source[:280] + "110100" + source[281:]
                if active:
                    changed = changed[:345] + "1100" + changed[346:]
                # The two series use identical profiles and APLs but must
                # reject each other's specialization talent signatures.
                report = fixture("low", ctl)
                original = changed.ljust((len(changed) + 5) // 6 * 6, "0")
                self.assertEqual(bits(full_ctl.talents), original)
                with self.assertRaisesRegex(ValueError, "talents"):
                    verify_full.reference(report, "low", branch, full_ctl)
                with self.assertRaisesRegex(ValueError, "talents"):
                    verify.reference(fixture("low", full_ctl), "low", branch, ctl)
                # Full nodes 90390 (112259) and 90387 (112255) are now
                # absent. Drop from right to left to preserve bit indices.
                for bit in (239, 234):
                    self.assertEqual(changed[bit : bit + 4], "1100")
                    changed = changed[:bit] + "0" + changed[bit + 4 :]
                self.assertEqual(
                    bits(ctl.talents), changed.ljust((len(changed) + 5) // 6 * 6, "0")
                )
        with self.assertRaises(ValueError):
            verify.actor("high", "thane", verify.Control(100, 1, 1))

    def test_double_proc_stack_overflow_and_clipping(self):
        for active in (0, 1):
            control = verify.Control(15, 0, active)
            for clip in (False, True):
                row = verify.reference(
                    fixture("low", control, clip), "low", "thane", control
                )
                measure.SERIES.check(row, "thane", control, "synthetic", reference=True)
                for key, amount in dict(
                    avatar_per_s=14,
                    avatar_starts_per_s=14 + active,
                    avatar_procs_per_s=2 * active,
                    avatar_uptime=280 + 8 * active - int(clip),
                    blast_granted_per_s=35 + 28 * active,
                    blast_wasted_per_s=2 + active,
                    blast_overflow_events_per_s=2,
                ).items():
                    self.assertAlmostEqual(
                        row["simc_" + key] * study.cd.SECONDS, amount
                    )
        for change in (
            lambda p: p["stats"][-1].update(id=0),
            lambda p: p["stats"][-1].update(compound_amount=1),
            lambda p: p["stats"][-1].update(num_executes={"mean": 1}),
            lambda p: p["stats"].pop(),
            lambda p: p["buffs"][-1].update(overflow_total=5),
            lambda p: p["buffs"][-2].update(refresh_count=1),
            lambda p: p.update(talents=verify.TALENTS[0, 0]),
        ):
            report = fixture("low", control)
            change(report["sim"]["players"][0])
            with self.assertRaises(ValueError):
                verify.reference(report, "low", "thane", control)

    def test_reject_inconsistent_forecasts_even_with_balanced_uptime(self):
        self.folder.mkdir()
        write(self.folder / "avatar-storm-100.csv", forecasts(100))
        write(self.folder / "avatar-storm-15.csv", forecasts(15))
        self.assertEqual(len(measure.predictions(self.folder)), 8)
        prior = forecasts(15)[1]
        for change in (
            dict(storm_surge=1),
            dict(capacitance=1),
            dict(avatar=0),
            dict(avatar_of_the_storm=0),
            dict(recklessness=1),
            dict(overlap=0.001),
            dict(avatar_procs_per_s=0.001, avatar_uptime=0.204),
            dict(avatar_uptime=0.7),
            dict(avatar_extensions_per_s=1e-12),
            dict(thunder_wait_rounding=1e-12),
            dict(blast_granted_per_s=0.056, blast_wasted_per_s=0.003),
            dict(lightning_per_s=prior["lightning_per_s"] + 0.001),
        ):
            rows = forecasts(15)
            rows[1].update(change)
            write(self.folder / "avatar-storm-15.csv", rows)
            with self.subTest(change=change), patch.object(base, "native") as native:
                with self.assertRaises(ValueError):
                    list(measure.compare(self.folder, "unused"))
                native.assert_not_called()

    def test_talent_flags_and_separate_schemas(self):
        self.folder.mkdir()
        for series, wrong in ((measure, full_forecasts), (full, forecasts)):
            for health, filename in series.SERIES.files.items():
                write(self.folder / filename, wrong(health))
            with self.assertRaises(ValueError):
                series.predictions(self.folder)

        write(self.folder / "avatar-storm-full-100.csv", full_forecasts(100))
        for flag in (
            "improved_raging_blow",
            "wrath_and_fury",
            "flashing_skies",
            "avatar",
        ):
            rows = full_forecasts(15)
            rows[-1][flag] = 0
            write(self.folder / "avatar-storm-full-15.csv", rows)
            with self.subTest(flag=flag), patch.object(base, "native") as native:
                with self.assertRaisesRegex(ValueError, flag):
                    list(full.compare(self.folder, "unused"))
                native.assert_not_called()

    def test_frozen_predictions_and_offline_audit(self):
        self.check_study(measure, verify, forecasts, "avatar-storm")

    def test_full_predictions_and_offline_audit(self):
        self.check_study(full, verify_full, full_forecasts, "avatar-storm-full")

    def check_study(self, series, adapter, make_forecasts, name):
        commands = []
        reports = {
            adapter.actor(p, b, adapter.Control(h, cap, active)): fixture(
                p, adapter.Control(h, cap, active)
            )
            for h in study.cd.HEALTH
            for p in base.PROFILES
            for b, cap, active in adapter.MODES
        }

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, make_forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(
                    command[2].name, "measure_fury_" + name.replace("-", "_") + ".py"
                )
                with patch.object(
                    base,
                    "native",
                    side_effect=lambda binary, actor, n, seconds: reports.pop(actor),
                ), patch.object(base, "verify_binary"):
                    write(path, list(series.compare(self.folder, "simc")))
            return dict(
                file=path.name,
                seconds=0.1,
                max_rss_kib=100,
                sha256=sha256(path.read_bytes()).hexdigest(),
            )

        with patch.object(study, "measure", side_effect=fake):
            series.run("model", self.folder, "simc")
        self.assertEqual(
            commands[:2],
            [
                ["model", "5", f"--{name}"],
                ["model", "5", f"--{name}", "--execute"],
            ],
        )
        self.assertFalse(reports)
        records, cases = series.audit(self.folder)
        self.assertEqual(len(cases), 8)
        self.assertEqual(len(list(series.gains(cases))), 4)
        with redirect_stdout(io.StringIO()) as out:
            series.show(records, cases)
        self.assertIn("Avatar of the Storm", out.getvalue())
        path = self.folder / f"{name}-reference.csv"
        rows = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        for change in (
            dict(simc_avatar_procs_per_s=0),
            dict(simc_avatar_starts_per_s=0.04),
            dict(simc_avatar_expirations_per_s=0),
            dict(simc_blast_from_avatar_per_s=0),
            dict(simc_blast_overflow_events_per_s=0),
            dict(simc_avatar_uptime=0.8),
            dict(simc_avatar_per_s=0.01),
        ):
            write(path, [rows[0], dict(rows[1], **change), *rows[2:]])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                series.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
