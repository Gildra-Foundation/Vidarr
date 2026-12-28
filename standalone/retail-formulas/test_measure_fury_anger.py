"""Offline variable-cooldown controls. Never invoke a model or SimC."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_fury_anger_performance as performance
import measure_fury_anger as measure
import measure_fury_cooldowns as study
import verify_fury_abandon as abandon
import verify_fury_anger as verify
import verify_fury_berserker as berserker
import verify_fury_cooldowns as cd
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_berserker import fixture as ordinary, forecasts as ranked
from test_measure_fury_sudden import read


def forecasts(health):
    result = []
    for row in ranked(health):
        k = row["berserker_rank"]
        reduction = row["spent"] / 20 - (0.000035 if health == 15 else 0)
        rate = (1 + reduction - 0.02) / 90
        row.update(
            anger_reduction_per_s=reduction,
            anger_excess_per_s=0.02,
            recklessness_per_s=rate,
            recklessness_uptime=rate * (18 if k == 4 else 12),
            activation_rage_per_s=50 * rate,
        )
        if k == 1:
            result.append(
                dict(
                    row,
                    berserker_rank=0,
                    berserk_mean_stacks=0,
                    berserk_uptime=0,
                    berserk_granted_per_s=0,
                )
            )
        if k == 4:
            grants = row["rampage_per_s"] + 3 * rate - 0.005
            row.update(berserk_granted_per_s=grants, berserk_mean_stacks=8 * grants)
        result.append(row)
    return result


def fixture(profile, control):
    k = control.berserker_rank
    report = ordinary(profile, berserker.Control(control.health, 1, 0, max(k, 1)))
    player = report["sim"]["players"][0]
    player["talents"] = control.talents
    # The extra spend permits a fifteenth activation. Replace 50 rage
    # of the other fixture's generation so both ledgers still balance.
    next(a for a in player["stats"] if a["name"] == "recklessness")["num_executes"][
        "mean"
    ] = 15
    player["gains"][0]["rage"].update(actual=730, count=15)
    player["gains"][1]["rage"]["actual"] -= 50
    reck = next(b for b in player["buffs"] if b["name"] == "recklessness")
    duration = 18 if k == 4 else 12
    bins = ([1] * duration + [0] * (84 - duration)) * 15
    reck.update(
        start_count=15, uptime=100 * sum(bins) / cd.SECONDS, stack_uptime={"data": bins}
    )
    if not k:
        player["buffs"].pop()
    if k == 4:
        buff = player["buffs"][-1]
        bins = buff["stack_uptime"]["data"] + [3] * 8
        buff.update(
            start_count=buff["start_count"] + 1,
            uptime=100 * len(bins) / cd.SECONDS,
            stack_uptime={"data": bins, "mean": sum(bins) / len(bins)},
        )
    return report


class Anger(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_one_class_talent_changes_only_node_108543(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def bits(text):
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        for h in cd.HEALTH:
            for branch, reck, avatar, k in verify.MODES:
                ctl = verify.Control(h, reck, avatar, k)
                old = berserker.Control(h, 1, 0, k) if k else abandon.Control(h, 1, 0)
                before = bits(old.talents)
                self.assertEqual(before[358], "0")
                # One full, non-choice rank. The tiered node after it
                # changes the amount of zero padding at the end.
                self.assertEqual(
                    bits(ctl.talents).rstrip("0"),
                    (before[:358] + "1100" + before[359:]).rstrip("0"),
                )
                text = verify.actor("high", branch, ctl)
                self.assertIn("class_talents=112182:1/112216:1/134032:1/", text)
                self.assertEqual(
                    text.replace("/134032:1", ""), abandon.actor("high", branch, old)
                )
        for branch, k in (("thane", 1), ("slayer", 5)):
            with self.assertRaises(ValueError):
                verify.actor("low", branch, verify.Control(15, 1, 0, k))

    def test_dynamic_warmup_and_finite_cooldown_bounds(self):
        for h in cd.HEALTH:
            for k in (0, 4):
                ctl = verify.Control(h, 1, 0, k)
                report = fixture("low", ctl)
                row = verify.reference(report, "low", "slayer", ctl)
                measure.SERIES.check(row, "slayer", ctl, "fixture", True)
                self.assertEqual(row["simc_activation_count_with_warmup"], 15)
                top = row["simc_anger_reduction_upper_per_s"]
                self.assertAlmostEqual(top, row["simc_spent"] / 20)
                self.assertAlmostEqual(
                    top - row["simc_anger_reduction_lower_per_s"],
                    0.001 * row["simc_execute_per_s"],
                )
                self.assertGreaterEqual(row["simc_anger_excess_upper_per_s"], 0)
                self.assertEqual(row["simc_berserk_mean_stacks"] > 0, k == 4)
                # A non-discounted warmup cannot supply 16 cooldowns
                # at full target health on this small synthetic ledger.
                if h == 100:
                    player = report["sim"]["players"][0]
                    extra = 1 / (cd.ITERATIONS + 1)
                    player["gains"][0]["rage"].update(
                        count=15 + extra, actual=730 + 50 * extra
                    )
                    player["gains"][1]["rage"]["actual"] -= 50 * extra
                    with self.assertRaisesRegex(ValueError, "Recklessness"):
                        verify.reference(report, "low", "slayer", ctl)

    def test_reject_fixed_timer_wrong_spend_or_rank_before_verification(self):
        self.folder.mkdir()
        write(self.folder / "anger-100.csv", forecasts(100))
        path = self.folder / "anger-15.csv"
        rows = forecasts(15)
        write(path, rows)
        self.assertEqual(len(measure.predictions(self.folder)), 20)
        row = rows[0]
        after_refund = (row["spent"] - row["refunded"]) / 20
        for change in (
            dict(heroes=1),
            dict(berserker_rank=5),
            dict(avatar=1),
            dict(berserk_mean_stacks=0.5),
            dict(
                anger_reduction_per_s=after_refund,
                anger_excess_per_s=1 + after_refund - 90 * row["recklessness_per_s"],
            ),
            dict(anger_excess_per_s=0),
            dict(activation_rage_per_s=0.05),
            dict(
                recklessness_per_s=1 / 90,
                recklessness_uptime=12 / 90,
                activation_rage_per_s=50 / 90,
                anger_excess_per_s=row["anger_reduction_per_s"],
            ),
        ):
            write(path, [dict(row, **change), *rows[1:]])
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        write(path, rows[1:])
        with patch.object(base, "verify_binary") as native:
            with self.assertRaises(ValueError):
                list(measure.compare(self.folder, "unused"))
            native.assert_not_called()

    def test_freeze_both_forecasts_before_twenty_actors_and_audit(self):
        commands = []
        reports = {
            verify.actor(p, b, verify.Control(h, r, a, k)): fixture(
                p, verify.Control(h, r, a, k)
            )
            for h in cd.HEALTH
            for p in base.PROFILES
            for b, r, a, k in verify.MODES
        }

        def native(binary, text, n, seconds):
            self.assertEqual((binary, n, seconds), ("simc", 300, 1260))
            return reports.pop(text)

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, forecasts(15 if "--execute" in command else 100))
            else:
                self.assertEqual(command[2].name, "measure_fury_anger.py")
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
        self.assertEqual(
            commands[:2],
            [["model", "5", "--anger"], ["model", "5", "--anger", "--execute"]],
        )
        self.assertEqual(len(commands), 3)
        self.assertFalse(reports)
        _, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 20)
        zero = {
            k[:-1]: dict(dps=v["dps"], simc_dps=v["simc_dps"])
            for k, v in cases.items()
            if not k[-1]
        }
        ranked = {
            k: dict(dps=v["dps"] / (1 + k[-1]), simc_dps=v["simc_dps"] / 2)
            for k, v in cases.items()
            if k[-1]
        }
        with patch.object(
            measure.abandon, "audit", return_value=([], zero)
        ), patch.object(measure.berserker, "audit", return_value=([], ranked)):
            changes = list(measure.gains(cases))
        self.assertEqual(len(changes), 20)
        for _, _, rank, model, simc in changes:
            self.assertAlmostEqual(model, 100 * rank)
            self.assertAlmostEqual(simc, 100 if rank else 0)

        # A remeasurement may change the residual within tolerance. Even a
        # rehashed, internally valid graph of a different size must fail.
        repeat = self.folder / "speed"
        with patch.object(performance, "measure", side_effect=fake):
            performance.run("model", repeat)
        path = repeat / "anger-15.csv"
        data = read(path)
        timing = repeat / "measurements.csv"
        records = read(timing)
        for field, value in [
            ("residual", 1e-12),
            ("residual", 0.001),
            ("links", int(data[0]["links"]) + 1),
        ]:
            write(path, [dict(data[0], **{field: value}), *data[1:]])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(timing, records)
            if value == 1e-12:
                with patch("builtins.print"):
                    self.assertEqual(len(performance.audit(self.folder, repeat)), 2)
            else:
                with self.assertRaises(ValueError):
                    performance.audit(self.folder, repeat)

        path = self.folder / "anger-reference.csv"
        data = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        for change in (
            dict(actor_sha256="changed"),
            dict(berserker_rank=2),
            dict(simc_anger_reduction_lower_per_s=0.1),
            dict(simc_anger_excess_upper_per_s=0.15),
            dict(simc_recklessness_uptime=0.12),
            dict(simc_anger_reduction_upper_per_s=0.3),
            dict(simc_recklessness_per_s=0.04),
            dict(simc_activation_received_with_warmup=720),
            dict(simc_berserk_granted_per_s=0.1),
        ):
            write(path, [*data[:-1], dict(data[-1], **change)])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
