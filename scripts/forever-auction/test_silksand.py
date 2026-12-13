from copy import deepcopy
from types import SimpleNamespace
import unittest

from native_hand_controls import bind, checked_row, read_table, STANDARD_HASH, STANDARD_TABLE
from native_hands import translate
from variants import MarketCatalog


class SilksandTest(unittest.TestCase):
    def setUp(self):
        self.item = dict(id=15964, name="Silksand Star", icon="inv_misc_orb_02", type=13, weaponType=5,
                         handType=3, weaponSpeed=2, reqLvl=39, phase=1, quality=2,
                         sources=[dict(drop=dict(difficulty=1, npcId=7272, zoneId=1176))],
                         scalingOptions={"0": dict(randPropPoints=10, stats={"2": 2, "13": 9}, ilvl=44)})
        self.catalog = MarketCatalog([deepcopy(self.item)], [])
        self.controls = read_table(STANDARD_TABLE, STANDARD_HASH)["controls"]

    def table(self, spec, slot="OffHand"):
        engine, race, original = self.controls[spec]
        return bind(spec, engine, {"race": race}, dict(original), SimpleNamespace(catalog=self.catalog),
                    None, [dict(item={"id": 15964}, slot=slot)])[-1]

    def test_scoped_copy_and_no_generic_speed_exception(self):
        for spec in ("mage-fire", "warlock-destruction", "warrior-fury", "rogue-combat"):
            table = self.table(spec)
            row = checked_row(table, self.catalog, "spec", spec, "off_hand", 15964, 15964)
            self.assertEqual(row["stats"], {"stamina": 2, "spirit": 9})
            self.assertEqual(row["equipSlots"], ["off_hand"])
            self.assertIsNone(row["subclass"])
            self.assertNotIn("weaponSpeed", row)
            self.assertEqual(self.catalog.items[15964], self.item)
        with self.assertRaisesRegex(ValueError, "Unverified off-hand"):
            translate(self.catalog, 15964, "spec", 15964)

    def test_exclude_unmeasured_slots_and_profiles(self):
        for spec in self.controls:
            if spec not in {"mage-fire", "rogue-combat", "warrior-fury", "warlock-destruction"}:
                with self.assertRaises(ValueError):
                    self.table(spec)
        for slot in ("MainHand", "Ranged"):
            with self.assertRaises(ValueError):
                self.table("mage-fire", slot)

    def test_reject_changed_item_before_and_after_binding(self):
        table = self.table("mage-fire")
        for field, value in (("weaponSpeed", 1.5), ("weaponType", 7), ("itemEffects", [1]), ("sources", [])):
            self.catalog.items[15964] = self.item | {field: value}
            with self.assertRaises(ValueError):
                self.table("mage-fire")
            with self.assertRaises(ValueError):
                checked_row(table, self.catalog, "spec", "mage-fire", "off_hand", 15964, 15964)
