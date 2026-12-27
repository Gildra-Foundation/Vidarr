"""Contract checks for the external verifier. No SimC installation required."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import measure_fury_rotation as measure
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

    def test_require_hero_signature_per_prediction(self):
        def read(flags, heroes):
            rows = ["profile,branch,dps,ww_dps,heroes,extra"]
            for (p, b), flag in zip(check.CASES, flags, strict=True):
                rows.append(f"{p},{b},5,0,{flag},0")
            return check.predictions(io.StringIO("\n".join(rows)), heroes)

        self.assertEqual(len(read("1111", True)), 4)
        self.assertEqual(len(read("0000", False)), 4)
        for flags, heroes in [
            ("1111", False),
            ("0000", True),
            ("1101", True),
            ("0002", False),
        ]:
            with self.assertRaises(ValueError):
                read(flags, heroes)
        rows = ["profile,branch,dps"] + [f"{p},{b},5" for p, b in check.CASES]
        with self.assertRaises(ValueError):
            check.predictions(io.StringIO("\n".join(rows)), True)

    def test_base_input_signatures_and_hero_scope(self):
        # Original actor hashes from the four non-hero control inputs.
        hashes = (
            "1bf067d0a5534e22b913eadd0a091a0a3e9ae9813af634b0a3ba2e28ec43b4fe",
            "35cbfe422c484964f8263a454158d7a26c24b523b32650911b9c527db600048b",
            "b560e5aea456b035460d421b388aef9adff020431928e78aaeb54e5d540c75f8",
            "48aa0220d625e484c330265e63dae5a1f330f44f20394b85ad1c6c2c4ad780a5",
        )
        for (profile, branch), digest in zip(check.CASES, hashes, strict=True):
            original = check.actor(profile, branch)
            self.assertEqual(check.sha256(original.encode()).hexdigest(), digest)
            patched = check.actor(profile, branch, heroes=True)
            if branch == "slayer":
                self.assertEqual(
                    patched.replace("hero_talents=117411:1\n", ""), original
                )
                self.assertIn("hero_talents=117411:1\n", patched)
            else:
                self.assertIn("hero_talents=117400:1/117413:1/117389:1\n", patched)
                self.assertIn("/112205:1/", patched)
                self.assertIn("actions+=/thunder_clap\n", patched)
                self.assertNotIn("whirlwind", patched)

    def test_hero_stance_and_executioner(self):
        r = report()
        p = r["sim"]["players"][0]
        p["talents"] = check.HERO_TALENTS["slayer"]
        p["stats"].append(
            dict(name="slayers_strike", compound_amount=1200, num_executes={"mean": 30})
        )
        p["collected_data"]["dps"]["mean"] = 7
        p["buffs"].append(dict(name="executioner", uptime=80))
        result = check.reference(r, "low", "slayer", 300, 1200, True)
        self.assertEqual(result["simc_executioner_fraction"], 0.8)
        self.assertEqual(result["simc_slayers_strike_dps"], 1.0)
        self.assertEqual(result["simc_lightning_strike_raging_blow_dps"], 0.0)
        with self.assertRaises(ValueError):
            check.reference(r, "low", "slayer", 300, 1200)

    def test_thane_child_hits_are_not_double_counted(self):
        r = report()
        p = r["sim"]["players"][0]
        p.update(name="low_thane", talents=check.HERO_TALENTS["thane"])
        for hit in p["stats"]:
            if hit["name"] == "whirlwind":
                hit["name"] = "thunder_clap"
            if hit["name"] in ("thunder_clap", "raging_blow"):
                hit["children"] = [
                    dict(
                        name="lightning_strike_" + hit["name"],
                        id=435791,
                        compound_amount=300,
                        num_executes={"mean": 3},
                    )
                ]
        result = check.reference(r, "low", "thane", 300, 1200, True)
        for name in ("raging_blow", "thunder_clap"):
            self.assertEqual(result[f"simc_{name}_dps"], 0.75)
            self.assertEqual(result[f"simc_lightning_strike_{name}_dps"], 0.25)
        self.assertEqual(
            sum(v for k, v in result.items() if k.endswith("_dps") and k != "simc_dps"),
            result["simc_dps"],
        )
        p["stats"][3]["children"][0]["id"] = 1
        with self.assertRaises(ValueError):
            check.reference(r, "low", "thane", 300, 1200, True)

    def test_require_execute_signature_without_heroes(self):
        rows = ["profile,branch,dps,heroes,execute_phase"]
        rows.extend(f"{p},{b},5,0,1" for p, b in check.CASES)
        source = "\n".join(rows)
        self.assertEqual(len(check.predictions(io.StringIO(source), execute=True)), 4)
        with self.assertRaises(ValueError):
            check.predictions(io.StringIO(source))
        with self.assertRaises(ValueError):
            check.predictions(io.StringIO(source), heroes=True, execute=True)
        combined = source.replace(",0,1", ",1,1")
        self.assertEqual(
            len(check.predictions(io.StringIO(combined), heroes=True, execute=True)), 4
        )
        for invalid in (
            source.replace(",0,1", ",0,0", 1),
            source.replace(",0,1", ",1,1", 1),
            source.replace(",execute_phase", "").replace(",0,1", ",0"),
        ):
            with self.assertRaises(ValueError):
                check.predictions(io.StringIO(invalid), execute=True)

    def test_execute_preserves_actor_and_apl_order(self):
        for profile, branch, heroes in [
            (p, b, h) for p, b in check.CASES for h in (False, True)
        ]:
            actor = check.actor(profile, branch, heroes, execute=True)
            base, target = actor.split("enemy=")
            self.assertEqual(
                target, "execute_target_15\nenemy_fixed_health_percentage=15\n"
            )
            self.assertEqual(
                "".join(
                    line
                    for line in base.splitlines(keepends=True)
                    if not line.startswith("actions+=/execute")
                ),
                check.actor(profile, branch, heroes),
            )
            order = [
                a.split(",")[0] for a in check.actions(branch, heroes, execute=True)
            ]
            self.assertEqual(order.count("execute"), 5 if branch == "slayer" else 2)
            self.assertEqual(
                order.index("execute") < order.index("raging_blow"), branch == "slayer"
            )

    @staticmethod
    def with_execute():
        r = report()
        r["sim"]["targets"][0]["name"] = "execute_target_15"
        player = r["sim"]["players"][0]
        dps = player["collected_data"]["dps"]
        dps["mean"] = 7
        hands = [
            dict(name="execute_mainhand", id=280849, compound_amount=800),
            dict(name="execute_offhand", id=163558, compound_amount=400),
        ]
        player["stats"].append(
            dict(
                name="execute",
                id=5308,
                num_executes={"mean": 30},
                compound_amount=1200,
                children=hands,
            )
        )

        return r, player, hands

    def test_execute_uses_parent_counts_and_reconciles_both_hands(self):
        r, player, hands = self.with_execute()
        dps = player["collected_data"]["dps"]

        def verify():
            return check.reference(r, "low", "slayer", 300, 1200, execute=True)

        result = verify()
        self.assertEqual(result["simc_execute_per_s"], 0.025)
        self.assertEqual(result["simc_execute_dps"], 1)
        self.assertEqual(
            sum(v for k, v in result.items() if k.endswith("_dps") and k != "simc_dps"),
            result["simc_dps"],
        )
        player["stats"] = [s for s in player["stats"] if s["name"] != "rampage"]
        with self.assertRaises(ValueError):
            verify()
        dps["mean"] = 6
        self.assertEqual(verify()["simc_rampage_per_s"], 0)
        for bad in [
            [hands[0]],
            hands + [hands[0]],
            [hands[0], dict(hands[1], id=280849)],
            [hands[0], dict(hands[1], compound_amount=399)],
        ]:
            player["stats"][-1]["children"] = bad
            with self.assertRaises(ValueError):
                verify()

    def test_execute_preserves_only_two_weapon_hits_on_thane(self):
        r, player, hands = self.with_execute()
        player.update(name="low_thane", talents=check.HERO_TALENTS["thane"])
        hands[0]["compound_amount"] -= 300
        for parent in player["stats"]:
            if parent["name"] == "whirlwind":
                parent["name"] = "thunder_clap"
            if parent["name"] in ("execute", "thunder_clap", "raging_blow"):
                parent.setdefault("children", []).append(
                    dict(
                        name="lightning_strike_" + parent["name"],
                        id=435791,
                        compound_amount=300,
                        num_executes={"mean": 3},
                    )
                )

        def verify():
            return check.reference(r, "low", "thane", 300, 1200, True, True)

        result = verify()
        self.assertEqual(result["simc_execute_dps"], 0.75)
        self.assertEqual(result["simc_lightning_strike_execute_dps"], 0.25)
        self.assertEqual(result["simc_lightning_strike_execute_per_s"], 0.0025)
        self.assertEqual(result["simc_executioner_mean_stacks"], 0.0)
        self.assertEqual(
            sum(v for k, v in result.items() if k.endswith("_dps") and k != "simc_dps"),
            result["simc_dps"],
        )
        hands.append(hands[-1])
        with self.assertRaises(ValueError):
            verify()
        hands.pop()
        hands[-1]["id"] = 1
        with self.assertRaises(ValueError):
            verify()

    def test_execute_executioner_stack_seconds_and_zero_aura_delay(self):
        r, player, _ = self.with_execute()
        player["talents"] = check.HERO_TALENTS["slayer"]
        player["stats"].append(
            dict(
                name="slayers_strike", compound_amount=1200, num_executes={"mean": 150}
            )
        )
        player["collected_data"]["dps"]["mean"] = 8
        timeline = dict(mean=1800 / 1201, min=0, max=1.5, data=[1.5] * 1200 + [0])
        player["buffs"].append(
            dict(name="executioner", spell=445584, uptime=80, stack_uptime=timeline)
        )

        def verify():
            return check.reference(r, "low", "slayer", 300, 1200, True, True)

        result = verify()
        self.assertEqual(result["simc_executioner_mean_stacks"], 1.5)
        self.assertEqual(result["simc_executioner_fraction"], 0.8)
        self.assertEqual(result["simc_lightning_strike_execute_dps"], 0)
        timeline["max"] = 6
        with self.assertRaisesRegex(ValueError, "stack uptime"):
            verify()
        timeline["max"] = 1.5
        r["sim"]["options"]["default_aura_delay"] = 0.01
        with self.assertRaisesRegex(ValueError, "default_aura_delay"):
            verify()

    def test_measure_saves_both_grids_before_verifying_one(self):
        calls = []

        def fake(command, path):
            calls.append((command, path.name))
            if command[0] == "model":
                rows = ["profile,branch,dps,heroes,execute_phase"]
                rows.extend(f"{p},{b},5,1,1" for p, b in check.CASES)
                path.write_text("\n".join(rows))
            return {"file": path.name}

        with TemporaryDirectory() as work, patch.object(
            measure, "measure", side_effect=fake
        ):
            folder = Path(work) / "new"
            measure.run("model", "reference", folder, heroes=True, execute=True)
            self.assertEqual(
                [name for _, name in calls],
                [
                    "heroes-execute-5.csv",
                    "heroes-execute-1.csv",
                    "heroes-execute-reference.csv",
                ],
            )
            self.assertEqual(calls[0][0], ["model", "5", "--heroes", "--execute"])
            self.assertEqual(calls[1][0], ["model", "1", "--heroes", "--execute"])
            self.assertEqual(
                calls[2][0][-4:],
                ["reference", "--heroes", "--execute", folder / "heroes-execute-1.csv"],
            )
            with self.assertRaises(FileExistsError):
                measure.run("model", "reference", folder, heroes=True, execute=True)
