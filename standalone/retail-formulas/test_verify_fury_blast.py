"""Synthetic aggregate Thane totals. No simulator installation required."""

import io
import unittest

from test_verify_fury_cooldowns import fixture as controlled
import verify_fury_rotation as base
import verify_fury_blast as blast


def fixture(profile, control):
    report = controlled(profile, "thane", control)
    player = report["sim"]["players"][0]
    stats = player["stats"]
    stats.append(
        dict(
            name="thunder_clap",
            id=6343,
            num_executes=dict(mean=40),
            compound_amount=1200,
        )
    )
    player["gains"] = [
        dict(name="thunder_clap", rage=dict(count=40, actual=315, overflow=5))
    ]
    if control.thunder_blast:
        stats.append(
            dict(
                name="thunder_blast",
                id=435222,
                num_executes=dict(mean=30),
                compound_amount=1200,
            )
        )
        player["buffs"].append(
            dict(
                name="thunder_blast",
                spell=435615,
                uptime=15,
                start_count=28,
                refresh_count=7,
                overflow_stacks=2,
                overflow_total=2,
                expire_count=2,
            )
        )
        player["gains"].append(
            dict(name="thunder_blast", rage=dict(count=30, actual=282, overflow=18))
        )
    for action in stats:
        if action["name"] == "bloodthirst":
            action["num_executes"]["mean"] = 100
        name = "lightning_strike_" + action["name"]
        if name in blast.BOLTS:
            extra = control.flashing_skies and name == blast.BOLT
            count = action["num_executes"]["mean"] * (0.325 + extra)
            amount = count * 10
            action.setdefault("children", []).append(
                dict(
                    name=name,
                    id=435791,
                    num_executes=dict(mean=count),
                    compound_amount=amount,
                )
            )
            action["compound_amount"] += amount
    player["collected_data"]["dps"]["mean"] = (
        sum(s.get("compound_amount", 0) for s in stats) / blast.SECONDS
    )
    return report


class BlastReference(unittest.TestCase):
    def test_controlled_build_and_apl_scope(self):
        for h in blast.HEALTH:
            for branch, active, flash in blast.MODES:
                ctl = blast.Control(h, active, flash)
                text = blast.actor("low", branch, ctl)
                self.assertIn("112205:1", text)
                self.assertIn(
                    "hero_talents=117400:1/117413:1/117389:1"
                    + "/117382:1" * active
                    + "/117394:1" * flash
                    + "\n",
                    text,
                )
                self.assertNotIn("actions+=/recklessness", text)
                self.assertNotIn("actions+=/avatar", text)
                self.assertIn(f"enemy_fixed_health_percentage={h}\n", text)
                self.assertEqual("actions+=/execute" in text, h == 15)
                self.assertEqual(text.count("actions+=/thunder_blast"), 3 * active)
                self.assertEqual(text.count("actions+=/thunder_clap"), 2)
                if active:
                    self.assertLess(
                        text.index(
                            "actions+=/thunder_blast,if=buff.thunder_blast.stack=2|buff.avatar.remains<2"
                        ),
                        text.index("actions+=/bloodthirst"),
                    )
        for branch, ctl in (
            ("thane", blast.Control(100, 0, 1)),
            ("slayer", blast.Control(15, 1, 1)),
        ):
            with self.assertRaises(ValueError):
                blast.actor("high", branch, ctl)
        with self.assertRaisesRegex(ValueError, "Thunder Blast"):
            base.predictions(io.StringIO("profile,branch,dps,thunder_blast\n"))

    def test_thunder_blast_has_one_cast_and_up_to_two_bolts(self):
        for h in blast.HEALTH:
            for branch, active, flash in blast.MODES:
                ctl = blast.Control(h, active, flash)
                row = blast.reference(fixture("high", ctl), "high", branch, ctl)
                self.assertEqual(
                    row["simc_thunder_blast_dps"], active * 1200 / blast.SECONDS
                )
                self.assertAlmostEqual(
                    row["simc_lightning_strike_thunder_blast_per_s"],
                    active * 30 * (0.325 + flash) / blast.SECONDS,
                )
                self.assertAlmostEqual(
                    row["simc_thunder_blast_rage_per_cast_with_warmup"], 10 * active
                )
                self.assertAlmostEqual(
                    row["simc_blast_granted_per_s"], 35 * active / blast.SECONDS
                )
                self.assertAlmostEqual(
                    row["simc_blast_expired_lower_per_s"], 2 * active / blast.SECONDS
                )
                self.assertAlmostEqual(
                    row["simc_blast_expired_upper_per_s"], 3 * active / blast.SECONDS
                )
                total = sum(
                    v
                    for k, v in row.items()
                    if k.endswith("_dps")
                    and k not in ("simc_dps", "simc_lightning_dps")
                )
                self.assertAlmostEqual(total, row["simc_dps"])

    def test_expiry_counts_events_not_stacks(self):
        ctl = blast.Control(100, 1, 1)
        for modify in (
            lambda p: p.update(talents=blast.TALENTS[1, 0]),
            lambda p: p["stats"][-1].update(id=6343),
            lambda p: p["stats"][-1]["children"][0].update(id=0),
            lambda p: p["buffs"][-1].update(overflow_total=3),
            lambda p: p["buffs"][-1].update(expire_count=0),
            lambda p: p["buffs"][-1].update(expire_count=4),
            lambda p: p["buffs"][-1].update(start_count=15),
            lambda p: p["gains"][-1]["rage"].update(count=29),
        ):
            report = fixture("low", ctl)
            modify(report["sim"]["players"][0])
            with self.assertRaises(ValueError):
                blast.reference(report, "low", "thane", ctl)


if __name__ == "__main__":
    unittest.main()
