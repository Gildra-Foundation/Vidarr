import copy
import unittest

from native_hand_controls import checked_row, ranged_table, read_table, RANGED_HASH, RANGED_TABLE
from native_hands import translate
from native_ranged import stat_row
from variants import MarketCatalog


class PassiveRanged(unittest.TestCase):
    def setUp(self):
        self.item = dict(id=19,name="Control",type=14,rangedWeaponType=5,spellSchool=5,
                         weaponSpeed=1.6,scalingOptions={"0":dict(ilvl=40,stats={"4":6,"5":6},
                         weaponDamageMin=40,weaponDamageMax=85,unroundedDps=39.1)})

    def convert(self, **changes):
        return stat_row(MarketCatalog([self.item | changes], []),19)

    def test_explicit_projection(self):
        row = self.convert()
        self.assertEqual(row["stats"],dict(healingPower=6,spellPower=6,spellDamageOnly=6))
        self.assertEqual((row["subclass"],row["spellSchool"],row["equipSlots"]),("Wand",5,["ranged"]))
        with self.assertRaises(ValueError):
            translate(MarketCatalog([self.item],[]),19,"spec",19)
        del self.item["spellSchool"]
        self.assertEqual(self.convert(rangedWeaponType=4)["subclass"],"Thrown")
        with self.assertRaises(ValueError):
            self.convert()

    def test_unsupported_effects(self):
        for change in (dict(spellSchool=True), dict(spellSchool=7), dict(weaponSpeed=0),
                       dict(itemEffects=[{}]),dict(rangedWeaponType=4),dict(handType=1),
                       dict(mobTypes=[1]),dict(randomSuffixOptions=[1]),dict(type=13)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.convert(**change)
        with self.assertRaisesRegex(ValueError,"StatSpellPiercing"):
            scaling = copy.deepcopy(self.item["scalingOptions"])
            scaling["0"]["stats"]["12"] = 1
            self.convert(scalingOptions=scaling)

    def test_scope_and_integrity(self):
        rows = read_table(RANGED_TABLE,RANGED_HASH)["rows"]
        self.assertEqual(len(rows),len({(r[0],r[1]) for r in rows}))
        self.assertFalse(any(r[0]=="hunter-marksmanship" or r[1] in (13534,274292) for r in rows))
        self.assertFalse(any(r[:2]==["rogue-combat",274160] for r in rows))
        self.assertTrue(any(r[:2]==["mage-fire",13938] for r in rows))
        with self.assertRaises(ValueError):
            read_table(RANGED_TABLE,"0"*64)
        with self.assertRaisesRegex(ValueError,"Unverified passive"):
            ranged_table({},"mage-fire",13938,self.item)

    def test_no_cross_slot(self):
        for slot in ("main_hand","off_hand","ranged"):
            with self.subTest(slot=slot), self.assertRaisesRegex(ValueError,"Different passive"):
                checked_row({"rangedItem":"forged"},MarketCatalog([self.item],[]),
                            "spec","mage-fire",slot,19,19)
