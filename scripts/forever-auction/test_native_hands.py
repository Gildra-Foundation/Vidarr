import unittest
from copy import deepcopy

from native_hands import require_baseline, translate
from variants import MarketCatalog
from verify_native_hands import check_state


class LastSlots(unittest.TestCase):
    def setUp(self):
        self.scaling = {
            "ilvl": 23,
            "stats": {"0": 7, "35": 7},
            "weaponDamageMin": 52,
            "weaponDamageMax": 78,
            "unroundedDps": 19.808466,
        }
        self.item = {
            "id": 872,
            "name": "Rockslicer",
            "type": 13,
            "weaponType": 1,
            "handType": 4,
            "weaponSpeed": 3.3,
            "scalingOptions": {"0": self.scaling},
        }

    def row(self, **changes):
        return translate(MarketCatalog([self.item | changes], []), 872, "spec", 872)

    def test_no_invented_or_duplicated_baseline(self):
        for spec, gear in (
            ("rogue-combat", {"main_hand": 0, "off_hand": 23456}),
            ("warrior-fury", {"off_hand": 18838}),
            ("paladin-retribution", {"main_hand": 0}),
            ("hunter-marksmanship", {"main_hand": 18838, "ranged": 0}),
        ):
            with self.assertRaisesRegex(ValueError, "empty native baseline"):
                require_baseline(spec, gear)
        require_baseline("warrior-fury", {"main_hand": 12584, "off_hand": 0})
        require_baseline("hunter-marksmanship", {"main_hand": 18838, "ranged": 18836})

    def test_explicit_placement(self):
        self.assertEqual(self.row()["equipSlots"], ["main_hand"])
        self.assertEqual(self.row()["slot"], "Two-Hand")
        self.assertEqual(self.row(handType=2)["equipSlots"], ["main_hand", "off_hand"])
        self.assertEqual(self.row(handType=3)["slot"], "Off Hand")
        self.item.pop("handType")
        self.item.pop("weaponType")
        self.assertEqual(
            self.row(type=14, rangedWeaponType=3)["equipSlots"], ["ranged"]
        )
        with self.assertRaises(ValueError):
            self.row(type=14, rangedWeaponType=5)

    def test_unknown_effects_or_incomplete_timing(self):
        for changes in (
            {"itemEffects": []},
            {"setId": 162},
            {"mobTypes": [1]},
            {"randomSuffixOptions": [5]},
            {"weaponSpeed": True},
            {"weaponSpeed": 0},
            {"weaponSpeed": float("nan")},
            {"qualityPower": 1},
        ):
            with self.assertRaises(ValueError):
                self.row(**changes)
        for changes in (
            {"weaponDamageMin": 80},
            {"weaponDamageMax": None},
            {"unroundedDps": 0},
            {"hp5": 1},
            {"weaponSkills": []},
        ):
            with self.assertRaises(ValueError):
                self.row(scalingOptions={"0": self.scaling | changes})

    def test_shield_and_held_item(self):
        self.item.pop("weaponSpeed")
        self.item.update(
            handType=3, scalingOptions={"0": {"ilvl": 30, "stats": {"2": 4}}}
        )
        a, b = self.row(weaponType=7), self.row(weaponType=5)
        self.assertEqual(a["subclass"], "Shield")
        self.assertIsNone(b["subclass"])
        self.assertEqual(b["slot"], "Held In Off-hand")
        with self.assertRaises(ValueError):
            self.row(weaponType=7, handType=2)
        state = {"ids": [120, 872], "shield": True, "dualWield": False, "off_hand": {}}
        for row, valid in [(a, True), (b, False)]:
            args = (
                "spec",
                {"main_hand": 120, "off_hand": 872},
                "off_hand",
                row,
                self.item,
                {},
                {"placement": state},
            )
            if valid:
                check_state(*args)
            else:
                with self.assertRaises(ValueError):
                    check_state(*args)

    def test_hidden_fallback_or_moved_slot_fails(self):
        row = self.row()

        def verify(state):
            check_state(
                "spec",
                {"main_hand": 872},
                "main_hand",
                row,
                self.item,
                {"scores": [12]},
                {"scores": [12], "placement": state},
            )

        state = {"ids": [872], "main_hand": row, "twoHand": True}
        verify(deepcopy(state))
        for delta in [
            {"ids": []},
            {"twoHand": False},
            *(
                {"main_hand": row | change}
                for change in (
                    {"weaponSpeed": 1},
                    {"id": 10},
                    {"subclass": "Sword"},
                    {"weaponDamageMax": 70},
                )
            ),
        ]:
            with self.assertRaises(ValueError):
                verify(state | delta)

    def test_paladin_effective_character(self):
        gear = {"main_hand": 90000872, "off_hand": 0}
        stats = {
            "weapon_min": 52,
            "weapon_max": 78,
            "weapon_speed": 3.3,
            "weapon_hands": "Two-Hand",
        }
        for change in [{}, {"weapon_speed": 3}, {"weapon_hands": "One-Hand"}]:
            result = {"stats": stats | change}
            args = (
                "paladin",
                gear,
                "main_hand",
                self.row(),
                self.item,
                result,
                dict(result, placement=gear),
            )
            if change:
                with self.assertRaises(ValueError):
                    check_state(*args)
            else:
                check_state(*args)
