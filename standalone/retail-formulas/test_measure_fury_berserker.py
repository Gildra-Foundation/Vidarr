"""Offline interleaved rank controls using synthetic forecasts and ledgers."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_berserker as measure
import measure_fury_cooldowns as study
import verify_fury_abandon as abandon
import verify_fury_berserker as verify
import verify_fury_cooldowns as cd
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_abandon import forecasts as ordinary
from test_measure_fury_sudden import read
from test_verify_fury_abandon import fixture as ordinary_report


def forecasts(health):
    result = []
    for row in ordinary(health):
        if row["branch"] != "slayer":
            continue
        for rank, price in enumerate((80, 65, 50, 50), 1):
            # 0.03 of 0.1 casts per second are under Recklessness.
            rampage = 0.03 * price + 0.07 * 80
            spent = rampage + row.get("execute_spend", 0)
            rate = row["recklessness_per_s"]
            grants = 0.1 + (3 * rate - 0.005 if rank == 4 else 0)
            result.append(
                dict(
                    row,
                    berserker_rank=rank,
                    rampage_reck_per_s=0.03,
                    recklessness_uptime=rate * (18 if rank == 4 else 12),
                    spent=spent,
                    refunded=0.02 * rampage,
                    generated=spent + row["wasted"] - 0.02 * rampage,
                    berserk_mean_stacks=8 * grants,
                    berserk_uptime=0.58,
                    berserk_granted_per_s=grants,
                )
            )
    return result


def fixture(profile, control):
    report = ordinary_report(profile, "slayer", control)
    player = report["sim"]["players"][0]
    rank = control.berserker_rank
    price = (80, 65, 50, 50)[rank - 1]
    # Four of twelve Rampages get the inside price, with one refund
    # at each price. Keep the warmup identical to a measured sample.
    rampage = next(a for a in player["stats"] if a["name"] == "rampage")
    rampage["resource_gain"]["rage"]["actual"] = 8 * 80 + 4 * price
    discount = 4 * (80 - price)
    refund = 8 + price / 10
    player["collected_data"]["resource_lost"]["rage"]["mean"] -= discount
    player["gains"][1]["rage"]["actual"] -= discount + refund
    player["gains"].append(
        dict(name="frothing_berserker", rage=dict(count=2, actual=refund, overflow=0))
    )
    manual = 0
    if rank == 4:
        manual = 14
        player["buffs"][-1].update(
            uptime=20, stack_uptime={"data": ([1] * 18 + [0] * 72) * 14}
        )
    # Four simultaneous Rampages are blocked at rank 4. Two other
    # Rampage grants overlap by four seconds at every rank.
    singles = 8 if manual else 12
    bins = [3] * 8 * manual + [1] * 8 * (singles - 2) + [1] * 4 + [2] * 4 + [1] * 4
    player["buffs"].append(
        dict(
            name="berserk",
            spell=1269349,
            start_count=manual + singles - 1,
            refresh_count=1,
            uptime=100 * len(bins) / cd.SECONDS,
            stack_uptime=dict(data=bins, mean=sum(bins) / len(bins)),
        )
    )
    return report


class Berserker(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "study"

    def test_tiered_node_and_exact_actor_change(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def bits(text):
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        old = bits(abandon.TALENTS[0])
        entries = (
            "137004:1",
            "137004:1/137003:1",
            "137004:1/137003:2",
            "137004:1/137003:2/137002:1",
        )
        for h in cd.HEALTH:
            ordinary_actor = abandon.actor("low", "slayer", abandon.Control(h, 1, 0))
            for rank, buy in enumerate(entries, 1):
                ctl = verify.Control(h, 1, 0, rank)
                text = verify.actor("low", "slayer", ctl)
                self.assertEqual(
                    text, ordinary_actor.replace("/119139:1", f"/119139:1/{buy}")
                )
                # M70 tiered node 110412 stores the cumulative rank in
                # six little-endian bits unless the node is fully ranked.
                selected = (
                    "1100" if rank == 4 else "111" + format(rank, "06b")[::-1] + "0"
                )
                raw = old[:399] + selected + old[400:]
                self.assertEqual(
                    bits(ctl.talents), raw.ljust((len(raw) + 5) // 6 * 6, "0")
                )
        for branch, rank in (("thane", 1), ("slayer", 0), ("slayer", 5)):
            with self.assertRaises(ValueError):
                verify.actor("high", branch, verify.Control(15, 1, 0, rank))

    def test_measured_bounds_and_asynchronous_stacks(self):
        for h in cd.HEALTH:
            for rank in range(1, 5):
                ctl = verify.Control(h, 1, 0, rank)
                row = verify.reference(fixture("low", ctl), "low", "slayer", ctl)
                measure.SERIES.check(row, "slayer", ctl, "fixture", True)
                amount = 50 if rank == 4 else 12
                self.assertAlmostEqual(
                    row["simc_berserk_granted_per_s"] * cd.SECONDS, amount
                )
                self.assertAlmostEqual(
                    row["simc_berserk_mean_stacks"] * cd.SECONDS, amount * 8
                )
                low, high = (
                    row[f"simc_rampage_reck_{side}_per_s"] * cd.SECONDS
                    for side in ("lower", "upper")
                )
                if rank == 1:
                    self.assertEqual(low, 0)
                    self.assertAlmostEqual(high, 12)
                elif h == 100:
                    self.assertAlmostEqual(low, 4)
                    self.assertAlmostEqual(high, 4)
                else:
                    self.assertLess(low, 4)
                    self.assertGreater(high, 4)
                    self.assertLessEqual(
                        row["simc_execute_spend_lower"], 900 / cd.SECONDS
                    )
                    self.assertGreaterEqual(
                        row["simc_execute_spend_upper"], 900 / cd.SECONDS
                    )

    def test_warmup_with_one_fewer_discount_does_not_change_measured_cost(self):
        control = verify.Control(100, 1, 0, 4)
        report = fixture("low", control)
        player = report["sim"]["players"][0]
        action = next(s for s in player["stats"] if s["name"] == "rampage")
        # Only the discarded iteration pays 30 extra and ends with 25
        # rather than 55 rage. All measured samples still have 4 discounts.
        action["resource_gain"]["rage"]["actual"] += 30 / (cd.ITERATIONS + 1)
        row = verify.reference(report, "low", "slayer", control)
        for side in ("lower", "upper"):
            self.assertAlmostEqual(
                row[f"simc_rampage_reck_{side}_per_s"], 4 / cd.SECONDS
            )
            self.assertEqual(row[f"simc_execute_spend_{side}"], 0)

    def test_all_forecasts_before_reference(self):
        self.folder.mkdir()
        write(self.folder / "berserker-100.csv", forecasts(100))
        path = self.folder / "berserker-15.csv"
        rows = forecasts(15)
        write(path, rows)
        self.assertEqual(len(measure.predictions(self.folder)), 16)
        for change in (
            dict(berserker_rank=5),
            dict(branch="thane"),
            dict(heroes=1),
            dict(avatar=1),
            dict(recklessness_uptime=12 / 91),
            dict(berserk_mean_stacks=0.5),
            dict(berserk_uptime=1.2),
            dict(berserk_granted_per_s=0.1, berserk_mean_stacks=0.8),
            dict(rampage_reck_per_s=0.05),
            dict(bloodbath_ticks_per_s=0.02),
            dict(refunded=0.16, generated=12 - 0.9),
            dict(spent=12, generated=12, refunded=0.16),
        ):
            write(path, [*rows[:-1], dict(rows[-1], **change)])
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.predictions(self.folder)
        write(path, rows[:-1])
        with patch.object(base, "verify_binary") as native:
            with self.assertRaises(ValueError):
                list(measure.compare(self.folder, "unused"))
            native.assert_not_called()

    def test_native_aggregate_failures(self):
        control = verify.Control(15, 1, 0, 4)
        for modify in (
            lambda p: p.update(talents=verify.TALENTS[3]),
            lambda p: p["buffs"][-1].update(spell=1269308),
            lambda p: p["buffs"][-1]["stack_uptime"].update(mean=1.5),
            lambda p: p["buffs"][-1].update(overflow_total=1),
            lambda p: p["gains"][-1]["rage"].update(actual=12.99),
            lambda p: p["stats"][-2]["num_ticks"].update(mean=90),
        ):
            report = fixture("low", control)
            modify(report["sim"]["players"][0])
            with self.assertRaises(ValueError):
                verify.reference(report, "low", "slayer", control)

    def test_full_bundle_and_rehashed_reference_failures(self):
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
                self.assertEqual(command[2].name, "measure_fury_berserker.py")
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
            [["model", "5", "--berserker"], ["model", "5", "--berserker", "--execute"]],
        )
        self.assertEqual(len(commands), 3)
        self.assertFalse(reports)
        _, cases = measure.audit(self.folder)
        self.assertEqual(len(cases), 16)
        # Compare with the matching rank zero, independent of order.
        prior = {
            k[:-1]: dict(dps=v["dps"] / 2, simc_dps=v["simc_dps"] / 3)
            for k, v in cases.items()
        }
        with patch.object(measure.abandon, "audit", return_value=([], prior)):
            changes = list(measure.gains(cases))
        self.assertEqual(len(changes), 16)
        for _, _, _, model, simc in changes:
            self.assertAlmostEqual(model, 100)
            self.assertAlmostEqual(simc, 200)

        path = self.folder / "berserker-reference.csv"
        data = read(path)
        manifest = self.folder / "measurements.csv"
        records = read(manifest)
        for change in (
            dict(actor_sha256="changed"),
            dict(berserker_rank=2),
            dict(simc_berserk_granted_per_s=0.1),
            dict(simc_berserk_mean_stacks=0.002),
            dict(simc_berserk_starts_per_s=0),
            dict(simc_recklessness_uptime=12 / 90),
            dict(simc_execute_spend_lower=0),
            dict(simc_rampage_reck_upper_per_s=0.2),
            dict(simc_refunded_with_warmup=0.4),
            dict(simc_generated_with_warmup=0.1),
            dict(simc_rampage_spent_with_warmup=900),
            dict(simc_frothing_count_with_warmup=5),
            dict(simc_end_rage=101),
            dict(error_pct=1),
        ):
            write(path, [*data[:-1], dict(data[-1], **change)])
            records[-1]["sha256"] = sha256(path.read_bytes()).hexdigest()
            write(manifest, records)
            with self.subTest(change=change), self.assertRaises(ValueError):
                measure.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
