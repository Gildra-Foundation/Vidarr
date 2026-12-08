import unittest
from copy import deepcopy

from native_loot import passive_row, validate_set_change
from variants import MarketCatalog


class AreaSets(unittest.TestCase):
    def setUp(self):
        chest = {
            "id": 275005, "name": "Krol'dok Warplate Chest", "icon": "inv_chest_plate01",
            "type": 5, "armorType": 4, "reqLvl": 41, "phase": 1, "quality": 3,
            "setName": "Krol'dok Battlegear", "setId": 2135, "areaTypes": [10],
            "sources": [{"drop": {"difficulty": 1, "npcId": 258964, "zoneId": 16842}}],
            "scalingOptions": {"0": {"randPropPoints": 26, "ilvl": 46,
                                    "stats": {"0": 10, "2": 10, "22": 13, "27": 490}}},
        }
        self.catalog = MarketCatalog([chest, dict(id=275006, setId=2135), dict(id=30)], [])

    def row(self, engine="spec", spec="warrior-fury", slot="chest", gear=(275005,)):
        return passive_row(self.catalog, 275005, engine, gear, spec=spec, slot=slot)

    def test_exact_profile_and_single_member(self):
        for row in (self.row(), self.row("paladin", "paladin-retribution")):
            self.assertEqual(row["stats"], dict(strength=10, stamina=10, defense=13, armor=490))
            self.assertEqual(row["equipSlots"], ["chest"])
        for patch in (dict(engine="paladin"), dict(spec=None), dict(spec="mage-fire"),
                      dict(slot="head"), dict(gear=()), dict(gear=[275005, 275006])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.row(**patch)

    def test_cannot_gain_or_break_a_set(self):
        for gear, changes in [
            ({"head": 275006}, {"chest": 275005}),
            ({"head": 275006, "chest": 275005}, {"chest": 30}),
            ({}, {"head": 275006, "chest": 275005}),
        ]:
            with self.assertRaises(ValueError):
                validate_set_change(self.catalog, gear, changes)

    def test_metadata_and_stats_are_bound(self):
        item = self.catalog.items[275005]
        for patch in (dict(areaTypes=[]), dict(areaTypes=[5]), dict(itemEffects=[1]),
                      dict(setId=2136), dict(setName="Other"), dict(scalingOptions={})):
            self.catalog.items[275005] = deepcopy(item) | patch
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.row()
