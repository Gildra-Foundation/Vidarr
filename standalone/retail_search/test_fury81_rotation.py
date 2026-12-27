"""Offline gate for the first 120 s of the level-81 Thane."""

import csv
from pathlib import Path
import unittest

from . import fury81_rotation as r


def fixture(index):
    path = Path(__file__).resolve().parents[2] / "docs/gildra-engine" / r.FILES[index]
    with path.open() as f:
        return list(csv.DictReader(f))


class Rotation(unittest.TestCase):
    def test_native_contract(self):
        fields = dict(line.split("=", 1) for line in r.profile().splitlines())
        actor = dict(
            name=fields["warrior"],
            level=81,
            race="blood_elf",
            specialization="Fury Warrior",
            talents=fields["talents"],
            **r.CONSUMES,
            gear={k: dict(encoded_item=v) for k, v in fields.items() if ",id=" in v},
            buffs_constant=[
                dict(name=k)
                for k in (
                    "battle_shout",
                    "skyfury",
                    "mark_of_the_wild",
                    "berserker_stance",
                )
            ],
            collected_data=dict(
                fight_length=dict(mean=120),
                dps=dict(count=1),
                buffed_stats=dict(
                    attribute=dict(strength=600),
                    stats=dict(
                        attack_power=630,
                        crit_rating=359,
                        haste_rating=240,
                        mastery_rating=401,
                        versatility_rating=31,
                    ),
                ),
            )
        )
        options = dict(
            iterations=1,
            threads=1,
            max_time=120,
            vary_combat_length=0,
            fixed_time=True,
            seed=301901,
            deterministic=0,
            optimal_raid=1,
            desired_targets=1,
            fight_style="Patchwerk",
        )
        report = dict(
            git_revision="18428cd",
            no_networking=True,
            sim=dict(players=[actor], options=options),
        )
        self.assertIs(r.validate(report), actor)
        for obj, key, wrong in [
            (options, "seed", 1),
            (options, "optimal_raid", 0),
            (actor, "talents", "other"),
            (actor, "temporary_enchant", "disabled"),
            (actor["gear"]["off_hand"], "encoded_item", ""),
        ]:
            original = obj[key]
            obj[key] = wrong
            with self.assertRaises(ValueError):
                r.validate(report)
            obj[key] = original

    def test_opening_and_cooldowns(self):
        rows = fixture(0)
        self.assertEqual(len(rows), 110)
        self.assertEqual(
            [(int(v["ms"]), v["action"], float(v["rage"])) for v in rows[:6]],
            [
                (0, "auto_attack", 0),
                (0, "charge", 7.6),
                (0, "recklessness", 27.6),
                (0, "potion", 77.6),
                (0, "rampage", 77.6),
                (977, "bloodbath", 39),
            ],
        )
        self.assertFalse({v["action"] for v in rows} - r.priorities() - {"wait"})
        self.assertEqual(
            [int(v["ms"]) for v in rows if v["action"] == "recklessness"],
            [0, 52267, 105848],
        )
        self.assertEqual(sum(int(v["wait_ms"]) for v in rows), 6986)
        self.assertIn("berserk=4", rows[5]["buffs"])
        self.assertIn("enrage=1", rows[5]["buffs"])

    def test_invalid_rage_or_time(self):
        step = dict(
            time=0.1, resources=dict(rage=30), resources_max=dict(rage=100), wait=0.013
        )
        data = dict(
            action_sequence=[step],
            executed_foreground_actions=dict(mean=0),
            waiting_time=dict(mean=0.013),
        )
        self.assertEqual(r.trace(data)[0]["wait_ms"], 13)
        for bad in (
            dict(time=120),
            dict(wait=0.0001),
            dict(resources=dict(rage=101)),
            dict(queue_failed=True),
        ):
            with self.assertRaises(ValueError):
                r.trace(dict(data, action_sequence=[step | bad]))

    def test_damage_and_procs(self):
        stats = fixture(1)
        self.assertEqual(len(stats), 22)
        self.assertAlmostEqual(
            sum(float(a["dps"]) for a in stats), 19902.860674708216, places=6
        )
        self.assertEqual(len([s for s in stats if s["spell"] == "435791"]), 3)
        buffs = {v["name"]: v for v in fixture(2)}
        self.assertEqual(int(buffs["lights_potential"]["active_ms"]), 30000)
        self.assertEqual(float(buffs["Skyfury (Off Hand)"]["starts"]), 6.0)
        actor = dict(
            stats=[
                dict(
                    name="source",
                    compound_amount=120.0,
                    children=[
                        dict(
                            name="hit",
                            id=123,
                            type="damage",
                            actual_amount=dict(mean=120.0),
                        )
                    ],
                )
            ],
            collected_data=dict(dmg=dict(mean=120.0), dps=dict(mean=1.0)),
        )
        self.assertEqual(r.damage(actor)[0]["dps"], 1.0)
        actor["stats"][0]["children"] = []
        with self.assertRaises(ValueError):
            r.damage(actor)
