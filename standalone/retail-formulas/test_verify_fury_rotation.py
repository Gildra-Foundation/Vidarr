"""Contract checks for the external verifier. No SimC installation required."""

import io
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import verify_fury_rotation as check


def report():
    """Artificial aggregate data for checking the interface and arithmetic."""
    stats = [
        dict(name=name, num_executes={"mean": 12}, compound_amount=1200)
        for name in (*check.HANDS, *check.ATTACKS)
    ]
    stats.extend([dict(name="berserker_stance"), dict(name="bloodthirst_heal")])
    player = dict(
        name="low_slayer",
        race="pandaren",
        level=90,
        role="attack",
        specialization="Fury Warrior",
        talents=check.TALENTS,
        world_lag=0,
        world_lag_stddev=0,
        brain_lag=0,
        brain_lag_stddev=0,
        **{f"reaction_{k}": 0 for k in check.REACTION},
        **dict.fromkeys(check.CONSUMABLES, "disabled"),
        gear={
            slot: dict(
                item_class=2,
                item_subclass=8,
                gildra_no_item_effects=True,
                gildra_weapon=dict(speedSeconds=3.6, minDamage=lo, maxDamage=hi),
            )
            for slot, lo, hi in [("main_hand", 300, 420), ("off_hand", 270, 378)]
        },
        stats=stats,
        buffs_constant=[dict(name="berserker_stance", uptime=100)],
        buffs=[dict(name="enrage", uptime=50)],
        collected_data=dict(
            buffed_stats=dict(
                attribute=dict(strength=1920),
                stats=dict(
                    attack_power=1920,
                    crit_rating=600,
                    haste_rating=1000,
                    mastery_rating=1000,
                    versatility_rating=100,
                ),
            ),
            fight_length=dict(count=300, min=1200, max=1200),
            dps=dict(count=300, mean=6, mean_std_dev=0.1),
        ),
    )
    target = dict(
        level=93, collected_data=dict(buffed_stats=dict(stats=dict(armor=1470)))
    )
    return dict(
        git_revision="18428cd",
        no_networking=True,
        sim=dict(
            players=[player],
            targets=[target],
            overrides={},
            sim_auras=[],
            options=dict(
                **check.settings(300, 1200),
                dbc=dict(version_used="Live", Live=dict(wow_version="12.1.0.69587")),
            ),
        ),
    )


class Verification(unittest.TestCase):
    def test_require_complete_frozen_inputs(self):
        rows = [
            "low,slayer,6.6,a",
            "low,thane,7,b",
            "high,slayer,8,c",
            "high,thane,9,d",
        ]

        def parse(items):
            return check.predictions(
                io.StringIO("profile,branch,dps,detail\n" + "\n".join(items))
            )

        self.assertEqual(parse(rows)[("low", "slayer")], 6.6)
        for invalid in [
            rows[:-1],
            rows + rows[:1],
            *[
                [f"low,slayer,{bad},z", *rows[1:]]
                for bad in ["0", "-1", "nan", "inf", ""]
            ],
        ]:
            with self.assertRaises(ValueError):
                parse(invalid)
        with self.assertRaises(ValueError):
            check.predictions(io.StringIO("profile,branch,dps,dps\n"))

    def test_single_target_lists_only(self):
        for profile, branch in check.CASES:
            actor = check.actor(profile, branch)
            self.assertNotIn("hero_talents=", actor)
            self.assertIn("actions=auto_attack,sync_weapons=1", actor)
            self.assertIn("position=back", actor)
            self.assertIn(
                "spec_talents=112261:1/112265:1/112259:1/112277:1/112268:1/112299:2/112255:1/112272:1/119112:1",
                actor,
            )
            order = [r.split(",")[0] for r in check.actions(branch)]
            self.assertEqual(order.count("rampage"), 6 if branch == "slayer" else 3)
            self.assertEqual(
                order[-2:],
                ["bloodthirst", "whirlwind" if branch == "slayer" else "raging_blow"],
            )
            self.assertEqual("whirlwind" in order, branch == "slayer")
            self.assertEqual(actor.count("weapon=sword2h_3.6speed_"), 2)
        with self.assertRaises(ValueError):
            check.actor("low", "slayer_aoe")

    def test_controlled_actor_and_aggregate_statistics(self):
        result = check.reference(report(), "low", "slayer", 300, 1200)
        self.assertEqual(result["simc_enrage_fraction"], 0.5)
        self.assertEqual(result["simc_rampage_per_s"], 0.01)
        self.assertEqual(result["simc_rampage_dps"], 1)
        self.assertEqual(result["simc_se"], 0.1)
        for change in (
            lambda s: s["options"].update(seed=1),
            lambda s: s["players"][0].update(talents="other"),
            lambda s: s["players"][0]["gear"]["off_hand"]["gildra_weapon"].update(
                maxDamage=420
            ),
            lambda s: s["targets"][0]["collected_data"]["buffed_stats"]["stats"].update(
                armor=0
            ),
            lambda s: s["players"][0]["collected_data"]["dps"].update(count=301),
            lambda s: s["players"][0]["stats"].pop(),
            lambda s: s["players"][0]["stats"][0].update(compound_amount=1),
        ):
            changed = report()
            change(changed["sim"])
            with self.assertRaises(ValueError):
                check.reference(changed, "low", "slayer", 300, 1200)

    def test_error_direction_and_no_predictions_in_native_request(self):
        binary = SimpleNamespace(open=lambda _: io.BytesIO(b""))
        expected = {key: 6.6 for key in check.CASES}
        with patch.object(
            check,
            "file_digest",
            return_value=SimpleNamespace(hexdigest=lambda: check.PIN),
        ), patch.object(check, "native", return_value=report()) as native:
            row = next(check.compare(expected, binary, 300, 1200))
            self.assertAlmostEqual(row["error_pct"], 10)
            native.assert_called_once_with(
                binary, check.actor("low", "slayer"), 300, 1200
            )
