"""Artificial aggregate reports for the two cooldown priority lists."""

import io
import unittest
from unittest.mock import patch

from test_verify_fury_sudden import fixture as sudden
import verify_fury_rotation as base
import verify_fury_cooldowns as cd


def fixture(profile, branch, control):
    report = sudden()
    sim = report["sim"]
    sim["targets"][0]["name"] = f"execute_target_{control.health}"
    sim["options"]["max_time"] = cd.SECONDS
    player = sim["players"][0]
    race, stats, weapons = base.PROFILES[profile]
    player.update(name=f"{profile}_{branch}", race=race, talents=control.talents)
    player["buffs"].pop()
    for hand, bounds in zip(player["gear"].values(), weapons, strict=True):
        hand["gildra_weapon"].update(minDamage=bounds[0], maxDamage=bounds[1])
    data = player["collected_data"]
    data["fight_length"].update(min=cd.SECONDS, max=cd.SECONDS)
    strength = stats[0] + (620 if profile == "low" else 622)
    data["buffed_stats"]["attribute"]["strength"] = strength
    data["buffed_stats"]["stats"].update(
        attack_power=strength, **dict(zip(base.STATS[1:], stats[1:], strict=True))
    )
    if control.health == 100:
        player["stats"].pop()
        data["resource_lost"]["rage"]["mean"] = 12 * 80
    if branch == "thane":
        player["stats"] = [s for s in player["stats"] if s["name"] != "whirlwind"]
    data["dps"]["mean"] = (
        sum(s.get("compound_amount", 0) for s in player["stats"]) / cd.SECONDS
    )
    for name in control.actions:
        _, spell, seconds = cd.BUTTONS[name]
        # Partial first/last buckets leave a nontrivial range for the joint uptime.
        bins = [0.5] + [1] * (seconds - 1) + [0.5] + [0] * (89 - seconds)
        player["buffs"].append(
            dict(
                name=name,
                spell=spell,
                start_count=14,
                uptime=100 * seconds / 90,
                stack_uptime={"data": bins * 14 + [0]},
            )
        )
        player["stats"].append(
            dict(name=name, id=spell, num_executes={"mean": 14}, compound_amount=0)
        )
    return report


class CooldownActors(unittest.TestCase):
    def test_talent_and_apl_scope(self):
        for health in cd.HEALTH:
            for branch, reck, avatar in cd.MODES:
                mode = cd.Control(health, reck, avatar)
                text = cd.actor("low", branch, mode)
                self.assertEqual("112281:1" in text, bool(reck))
                self.assertEqual("112285:1" in text, bool(avatar))
                self.assertNotIn("112301:", text)
                self.assertNotIn("hero_talents=", text)
                self.assertIn(f"enemy_fixed_health_percentage={health}\n", text)
                self.assertEqual("actions+=/execute" in text, health == 15)
                buttons = tuple(
                    line.split("/")[-1]
                    for line in text.splitlines()
                    if line.startswith("actions+=/")
                )
                self.assertEqual(buttons[: len(mode.actions)], mode.actions)
                self.assertEqual(
                    [a for a in buttons if a in cd.BUTTONS], list(mode.actions)
                )
        for mode in (
            cd.Control(100, 1, 1),
            cd.Control(100, 0, 0),
            cd.Control(35, 1, 0),
        ):
            with self.assertRaises(ValueError):
                cd.actor("low", "slayer", mode)
        for apl in (
            ("recklessness",),
            ("avatar", "recklessness"),
            ("recklessness", "avatar", "avatar"),
        ):
            with patch.object(
                base, "actions", return_value=apl
            ), self.assertRaisesRegex(ValueError, "APL"):
                cd.actor("low", "thane", cd.Control(15, 1, 1))
        with self.assertRaisesRegex(ValueError, "cooldowns"):
            base.predictions(io.StringIO("profile,branch,dps,avatar\n"))

    def test_aggregate_overlap_and_spend(self):
        for health in cd.HEALTH:
            for branch, reck, avatar in cd.MODES:
                mode = cd.Control(health, reck, avatar)
                values = cd.reference(
                    fixture("high", branch, mode), "high", branch, mode
                )
                self.assertAlmostEqual(
                    values["simc_execute_spend"],
                    (900 if health == 15 else 0) / cd.SECONDS,
                )
                self.assertEqual(values["simc_recklessness_per_s"], reck / 90)
                self.assertEqual(values["simc_avatar_per_s"], avatar / 90)
                self.assertAlmostEqual(
                    values["simc_overlap_lower"], reck * avatar * 11.5 / 90
                )
                self.assertAlmostEqual(
                    values["simc_overlap_upper"], reck * avatar * 12 / 90
                )

    def test_reject_modified_aggregate(self):
        control = cd.Control(100, 1, 1)
        for change in (
            lambda p: p.update(talents=cd.TALENTS[1, 0]),
            lambda p: p["buffs"][-1].update(start_count=13),
            lambda p: p["buffs"][-1].update(spell=1719),
            lambda p: p["buffs"][-1].update(stack_uptime={"data": [1]}),
            lambda p: p["stats"][-1].update(compound_amount=1),
            lambda p: p["stats"].pop(),
            lambda p: p["collected_data"]["resource_lost"]["rage"].update(mean=959),
        ):
            report = fixture("low", "thane", control)
            change(report["sim"]["players"][0])
            with self.assertRaises(ValueError):
                cd.reference(report, "low", "thane", control)


if __name__ == "__main__":
    unittest.main()
