"""Artificial aggregate reports only. No SimC installation required."""

import unittest
from unittest.mock import patch

from test_verify_fury_cooldowns import fixture as cooldowns
import verify_fury_abandon as verify
import verify_fury_cooldowns as cd
import verify_fury_rotation as base


def fixture(profile, branch, control):
    report = cooldowns(profile, branch, control)
    player = report["sim"]["players"][0]
    player["stats"].extend(
        [
            dict(
                name="bloodbath",
                id=335096,
                compound_amount=1200,
                num_executes={"mean": 30},
            ),
            dict(
                name="bloodbath_dot",
                id=113344,
                compound_amount=600,
                num_executes={"mean": 30},
                num_ticks={"mean": 60},
            ),
            dict(
                name="crushing_blow",
                id=335097,
                compound_amount=1200,
                num_executes={"mean": 42},
                children=[
                    dict(name="crushing_blow_mh", id=335098, compound_amount=800),
                    dict(name="crushing_blow_oh", id=335100, compound_amount=400),
                ],
            ),
        ]
    )
    data = player["collected_data"]
    data["dps"]["mean"] += 3000 / cd.SECONDS
    data["resource_overflowed"] = {"rage": {"mean": 30}}
    data["combat_end_resource"] = {"rage": {"mean": 55}}
    spent = data["resource_lost"]["rage"]["mean"]
    player["gains"] = [
        dict(name="recklessness", rage=dict(actual=680, overflow=20, count=14)),
        dict(
            name="melee_main_hand",
            rage=dict(actual=spent + 55 - 680, overflow=10, count=300),
        ),
    ]
    return report


class AbandonActors(unittest.TestCase):
    def test_exact_talents_and_priority_lists(self):
        for health in cd.HEALTH:
            for branch, reck, avatar in verify.MODES:
                control = verify.Control(health, reck, avatar)
                actor = verify.actor("low", branch, control)
                self.assertIn(
                    "112281:1" + ("/112285:1" if avatar else "") + "/119139:1\n", actor
                )
                self.assertNotIn("hero_talents", actor)
                self.assertNotIn("112301:", actor)
                self.assertIn(f"enemy_fixed_health_percentage={health}\n", actor)
                attacks = [
                    s[10:].split(",")[0]
                    for s in actor.splitlines()
                    if s.startswith("actions+=/")
                ]
                self.assertEqual("execute" in attacks, health == 15)
                buttons = [
                    a
                    for a in attacks
                    if a in (*base.ATTACKS, *verify.ATTACKS)
                    and a not in ("rampage", "whirlwind")
                ]
                if branch == "slayer":
                    self.assertEqual(
                        buttons,
                        ["crushing_blow", "bloodbath", "raging_blow", "bloodthirst"],
                    )
                else:
                    self.assertEqual(
                        buttons,
                        [
                            "bloodbath",
                            "crushing_blow",
                            "bloodbath",
                            "crushing_blow",
                            "raging_blow",
                            "bloodthirst",
                            "raging_blow",
                        ],
                    )
                    self.assertIn(
                        "bloodbath,if=buff.recklessness.up&buff.fury_mid2_4pc_crit.stack<2",
                        actor,
                    )
                    self.assertIn("crushing_blow,if=buff.hack_and_slash.up", actor)

                # Select 90388 in the M70 hash at bit 235, replacing 0 with 1100.
                def bits(text):
                    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
                    return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

                old = bits(cd.TALENTS[1, avatar])
                self.assertEqual(
                    bits(control.talents).rstrip("0"),
                    (old[:235] + "1100" + old[236:]).rstrip("0"),
                )
        with self.assertRaises(ValueError):
            verify.actor("high", "thane", verify.Control(15, 0, 1))
        with patch.object(
            base, "actions", return_value=("recklessness", "bloodbath")
        ), self.assertRaisesRegex(ValueError, "replacement"):
            verify.actor("low", "slayer", verify.Control(15, 1, 0))

    def test_parent_damage_and_tick_counts_separate(self):
        for h in cd.HEALTH:
            for branch, r, a in verify.MODES:
                control = verify.Control(h, r, a)
                row = verify.reference(
                    fixture("high", branch, control), "high", branch, control
                )
                self.assertEqual(row["simc_bloodbath_ticks_per_s"], 60 / cd.SECONDS)
                self.assertEqual(row["simc_bloodbath_per_s"], 30 / cd.SECONDS)
                self.assertEqual(row["simc_bloodbath_dps"], 1200 / cd.SECONDS)
                self.assertEqual(row["simc_bloodbath_dot_dps"], 600 / cd.SECONDS)
                self.assertEqual(row["simc_crushing_blow_per_s"], 42 / cd.SECONDS)
                self.assertEqual(row["simc_crushing_blow_dps"], 1200 / cd.SECONDS)
                self.assertAlmostEqual(
                    row["simc_activation_rage_per_s"], 700 / cd.SECONDS
                )
                self.assertGreaterEqual(
                    row["simc_activation_waste_upper_per_s"], 20 / cd.SECONDS
                )
                self.assertLessEqual(
                    row["simc_activation_waste_lower_per_s"], 20 / cd.SECONDS
                )

    def test_aggregate_changes_fail(self):
        mode = verify.Control(15, 1, 1)
        for modify in (
            lambda p: p.update(talents=cd.TALENTS[1, 1]),
            lambda p: p["stats"][-1]["children"][0].update(compound_amount=1),
            lambda p: p["stats"][-1]["children"][0].update(id=335100),
            lambda p: p["stats"][-2]["num_ticks"].update(mean=90),
            lambda p: p["stats"][-2].update(compound_amount=5),
            lambda p: p["stats"][-2]["num_executes"].update(mean=31),
            lambda p: p["gains"][0]["rage"].update(overflow=19),
            lambda p: p["gains"][0]["rage"].update(count=15),
            lambda p: p["gains"][1]["rage"].update(overflow=0),
            lambda p: p["collected_data"]["combat_end_resource"]["rage"].update(mean=0),
        ):
            report = fixture("low", "thane", mode)
            modify(report["sim"]["players"][0])
            with self.assertRaises(ValueError):
                verify.reference(report, "low", "thane", mode)

    def test_warmup_can_have_different_final_rage_and_overflow(self):
        mode = verify.Control(15, 1, 0)
        report = fixture("low", "slayer", mode)
        player = report["sim"]["players"][0]
        # An extra 5 overflowing on the warmup cast lowers the
        # final balance of the discarded fight by that amount.
        gain = player["gains"][0]["rage"]
        gain["overflow"] += 5 / 301
        gain["actual"] -= 5 / 301
        row = verify.reference(report, "low", "slayer", mode)
        self.assertAlmostEqual(
            row["simc_activation_waste_lower_per_s"],
            (20 * 301 + 5 - 35) / 300 / cd.SECONDS,
        )
        self.assertAlmostEqual(
            row["simc_activation_waste_upper_per_s"], (20 * 301 + 5) / 300 / cd.SECONDS
        )


if __name__ == "__main__":
    unittest.main()
