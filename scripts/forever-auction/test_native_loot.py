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

    def test_market_ring_uses_exact_suffix_without_mutating_the_base(self):
        from native_loot import market_suffix
        from variants import Variant
        ring = dict(id=11987, type=11, name="Iridium Circle", randomSuffixOptions=[12730,12731],
                    scalingOptions={"0":{"ilvl":43,"randPropPoints":10}})
        stats = [0]*39
        stats[13] = 10000
        spirit = dict(id=12730, name="of Spirit", stats=stats)
        catalog = MarketCatalog([ring],[spirit,dict(spirit,id=12731,stats=[10000]+[0]*38)])
        change = dict(acquisition="market", item={"id":11987,"randomSuffix":12730})
        variant = market_suffix(catalog, change)
        self.assertEqual(variant,Variant(11987,12730))
        row = passive_row(catalog,11987,"spec",suffix=variant)
        self.assertEqual(row["stats"],{"spirit":10})
        self.assertEqual(row["name"],"Iridium Circle of Spirit")
        self.assertEqual(passive_row(catalog,11987,"spec",suffix=Variant(11987,12731))["stats"],{"strength":10})
        self.assertNotIn("stats",ring["scalingOptions"]["0"])
        for patch in (dict(acquisition="owned"),dict(acquisition="loot"),dict(item={"id":11987,"randomSuffix":12732}),
                      dict(item={"id":11987,"randomSuffix":12730,"enchant":1})):
            with self.assertRaises(ValueError):
                market_suffix(catalog,change|patch)
        for patch in (dict(pseudoStats=[1]),dict(stats=[]),dict(stats=[True]*39),dict(effects=[1])):
            with self.assertRaises(ValueError):
                passive_row(MarketCatalog([ring],[spirit|patch]),11987,"spec",suffix=variant)
        with self.assertRaises(ValueError):
            passive_row(catalog,11987,"spec")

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

class NativeReceipt(unittest.TestCase):
    def setUp(self):
        from test_market_search import Picker, Fights
        from variants import Variant
        from market_search import run
        from player_gear import PlayerGear
        case = Picker()
        case.setUp()
        self.player = PlayerGear(case.p,case.catalog)
        self.book = case.book
        self.book.drops[Variant(3)] = [dict(boss="fixture")]
        self.winner = run(Fights(),case.p,case.catalog,self.book,1,10000,[10,11],"full",iterations=4)["bestDps"]

    def test_require_exact_market_and_dungeon_acquisitions(self):
        from native_loot import verified_swaps
        from copy import deepcopy
        def verify(winner,budget=10000,slots=(10,11)):
            return verified_swaps(self.player,self.book,winner,budget,slots)
        self.assertEqual(verify(self.winner),self.winner["changes"])
        for patch in (dict(copper=0),dict(lots=[]),dict(purchases=[]),dict(lots=[11,11])):
            with self.assertRaises(ValueError):
                verify(self.winner|patch)
        for key,value in (("slot","Head"),("oldItem",{}),("item",{"id":2,"enchant":22}),
                          ("item",{"id":2,"randomSuffix":1}),("acquisition","owned")):
            altered = deepcopy(self.winner)
            altered["changes"][0][key] = value
            with self.assertRaises(ValueError):
                verify(altered)
        with self.assertRaises(ValueError):
            verify(self.winner,budget=9999)
        with self.assertRaises(ValueError):
            verify(self.winner,slots=[10])
        altered = deepcopy(self.winner)
        next(c for c in altered["changes"] if c["acquisition"]=="loot")["sources"][0]["boss"]="other"
        with self.assertRaises(ValueError):
            verify(altered)

class NativeSelection(unittest.TestCase):
    def test_exact_preset_without_equipment_leakage(self):
        from market_jobs import demos,import_request,native_profile
        from types import SimpleNamespace
        from player_gear import RULES
        for name,control in demos().items():
            req = import_request(control)
            p = req["raid"]["parties"][0]["players"][0]
            key, = set(p) & RULES["specs"].keys()
            p["equipment"]["items"][1] = {}
            player = SimpleNamespace(spec=key,request=req,player=p)
            self.assertEqual(native_profile(player),name)
            req["encounter"]["duration"] += 1
            self.assertIsNone(native_profile(player))
            req["encounter"]["duration"] -= 1
            p["talentsString"] += "0"
            self.assertIsNone(native_profile(player))

    def test_two_goals_stay_separate_and_secondary_failure_is_bounded(self):
        from unittest.mock import patch
        from market_jobs import native_checks
        from test_market_search import Picker
        case = Picker()
        case.setUp()
        body = dict(profile=case.p,source="combined",budget=50,slots=[10,11])
        winners = dict(bestDps=dict(changes=[1]),bestValue=dict(changes=[2]))
        with patch("native_loot.compare",side_effect=[ValueError(),dict(gain=9)]) as compare:
            self.assertEqual(native_checks(body,case.catalog,case.book,winners),
                             dict(native={"unsupported":True},nativeValue={"gain":9}))
            self.assertEqual(compare.call_count,2)
        with patch("native_loot.compare",side_effect=RuntimeError()) as compare:
            winners["bestValue"] = winners["bestDps"]
            data = native_checks(body,case.catalog,case.book,winners)
            self.assertEqual(data["native"],data["nativeValue"])
            self.assertTrue(data["native"]["unavailable"])
            self.assertEqual(compare.call_count,1)
            for patch_ in (dict(source="market"),dict(primary={"duration":120})):
                self.assertEqual(native_checks(body|patch_,case.catalog,case.book,winners),{})

    def test_native_faction_is_separate_from_imported_player(self):
        from native_loot import preset_can_acquire
        race = dict(race="Human")
        self.assertTrue(preset_can_acquire(race,dict(id=11933),None))
        self.assertFalse(preset_can_acquire(race,dict(id=11933,factionRestriction=2),None))
        self.assertFalse(preset_can_acquire(race,dict(id=9398),[dict(location="uldaman",npcId=6907)]))
        self.assertTrue(preset_can_acquire(race,dict(id=18397),[dict(location="dire-maul",npcId=11487)]))
