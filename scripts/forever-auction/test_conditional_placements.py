"""Use the exact measured City of Dalaran row, including its source and bonus."""

import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from native_hand_controls import (
    CREATURE_HASH,
    CREATURE_TABLE,
    STANDARD_HASH,
    STANDARD_TABLE,
    bind,
    checked_row,
    read_table,
)
from variants import MarketCatalog

ITEM = {
    "id": 273033,
    "name": "Gravespike Repeater",
    "icon": "inv_weapon_crossbow_06",
    "type": 14,
    "rangedWeaponType": 2,
    "weaponSpeed": 2.3,
    "reqLvl": 26,
    "phase": 1,
    "quality": 3,
    "sources": [{"drop": {"difficulty": 1, "npcId": 247126, "zoneId": 16544}}],
    "scalingOptions": {
        "0": {
            "randPropPoints": 5,
            "weaponDamageMin": 28,
            "weaponDamageMax": 43,
            "unroundedDps": 15.421088,
            "stats": {"14": 8, "15": 8},
            "mobTypeStats": [{"mobTypes": [6], "stats": {"14": 9, "15": 9}}],
            "ilvl": 31,
        }
    },
    "mobTypes": [6],
}


class ConditionalPlacements(unittest.TestCase):
    def setUp(self):
        self.catalog = MarketCatalog([deepcopy(ITEM)], [])
        self.swap = {"item": {"id": 273033}, "slot": "Ranged"}

    def get(self, name="Humanoid", spec="rogue-combat", targets=None):
        engine, race, items = read_table(STANDARD_TABLE, STANDARD_HASH)["controls"][
            spec
        ]
        if targets is None:
            targets = [{"mobType": "MobType" + name}]
        p = SimpleNamespace(
            catalog=self.catalog, request={"encounter": {"targets": targets}}
        )
        return bind(spec, engine, {"race": race}, dict(items), p, None, [self.swap])[3]

    def row(self, table, target):
        return checked_row(
            table,
            self.catalog,
            "spec",
            "rogue-combat",
            "ranged",
            273033,
            273033,
            target=target,
        )

    def test_apply_bonus_once_without_changing_primary(self):
        for name, target, ap in (
            ("Humanoid", 6, 17),
            ("Dragonkin", 3, 8),
            ("Humanoid", 6, 17),
        ):
            row = self.row(self.get(name), target)
            self.assertEqual(row["stats"], {"attackPower": ap})
            self.assertEqual(self.catalog.items[273033], ITEM)

    def test_target_changes_and_unmeasured_targets(self):
        table = self.get()
        for other in (None, True, 3, 7):
            with self.assertRaises(ValueError):
                self.row(table, other)
        for targets in (
            [],
            [{}],
            [{"mobType": "MobTypeBeast"}],
            [{"mobType": "MobTypeHumanoid"}] * 2,
        ):
            with self.assertRaises(ValueError):
                self.get(targets=targets)

    def test_orc_racial_interaction_excludes_only_active_target(self):
        with self.assertRaisesRegex(ValueError, "Unverified creature placement"):
            self.get(spec="hunter-marksmanship")
        self.assertEqual(self.get("Dragonkin", "hunter-marksmanship")["target"], 3)

    def test_tampering_with_item_or_measurements(self):
        table = self.get()
        item = self.catalog.items[273033]
        item["scalingOptions"]["0"]["mobTypeStats"][0]["stats"]["14"] += 1
        with self.assertRaises(ValueError):
            self.get()
        with self.assertRaises(ValueError):
            self.row(table, 6)
        self.catalog.items[273033] = deepcopy(ITEM)
        with (
            patch("native_hand_controls.CREATURE_HASH", "0" * 64),
            self.assertRaises(ValueError),
        ):
            self.get()
        measured = read_table(CREATURE_TABLE, CREATURE_HASH)
        self.assertEqual(
            (len(measured["items"]), len(measured["placements"])), (17, 155)
        )
