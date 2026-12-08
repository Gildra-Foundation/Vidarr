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

    def test_isolate_paladin_builtin_records_and_reject_collisions(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from inventory import FOREVERSIMS
        from native_loot import combat_data,engine_id
        self.assertEqual(engine_id("spec",9479),9479)
        self.assertEqual(engine_id("paladin",9479),90009479)
        for key in (-1,0,True,1000000):
            with self.assertRaises(ValueError):
                engine_id("paladin",key)
        with TemporaryDirectory() as working:
            bundle = Path(working)
            (bundle/"FOREVERSIMS-REVISION").write_text(FOREVERSIMS)
            data = bundle/"data"
            data.mkdir()
            for filename in ("items.json","engine-items-extra.json"):
                (data/filename).write_text(json.dumps({"items":[{"id":90000030}]}))
            with self.assertRaisesRegex(ValueError,"override"):
                with combat_data(bundle,"paladin",self.catalog,{30}):
                    self.fail()
            (data/"engine-items-extra.json").write_text('{"items":[]}')
            with self.assertRaisesRegex(ValueError,"collision"):
                with combat_data(bundle,"paladin",self.catalog,{30}):
                    self.fail()
