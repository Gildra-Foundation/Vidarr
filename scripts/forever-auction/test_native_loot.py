import unittest
from native_loot import passive_row
from variants import MarketCatalog


class NativeDrops(unittest.TestCase):
    def setUp(self):
        self.scaling = {"ilvl":50,"stats":{"0":12,"2":4}}
        self.item = dict(id=30,type=3,name="Test shoulders",scalingOptions={"0":self.scaling})
        self.catalog = MarketCatalog([self.item],[])

    def test_exact_slot_and_permanent_stats(self):
        row = passive_row(self.catalog,30,"spec")
        self.assertEqual(row["stats"],dict(strength=12,stamina=4))
        self.assertEqual((row["slot"],row["equipSlots"]),("Shoulder",["shoulders"]))
        self.item["type"] = 11
        self.assertEqual(passive_row(self.catalog,30,"paladin")["equipSlots"],["finger1","finger2"])

    def test_reject_incomplete_conversions(self):
        for field in ("hp5","mobTypeStats","weaponSkills","unknown"):
            self.scaling[field] = 4
            with self.assertRaisesRegex(ValueError,"Extra scaling"):
                passive_row(self.catalog,30,"spec")
            del self.scaling[field]
        for patch in (dict(setId=1),dict(type=14),dict(itemEffects=[1]),dict(randomSuffixOptions=[5]),
                      dict(scalingOptions={"0":{"stats":{"12":3}}}),dict(scalingOptions={"0":{}})):
            with self.assertRaises(ValueError):
                passive_row(MarketCatalog([self.item|patch],[]),30,"spec")
