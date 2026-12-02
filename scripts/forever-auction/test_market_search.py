import gzip
from tempfile import TemporaryDirectory
import json
import unittest

from auctions import Buyouts
from market_search import run
from market_jobs import Jobs, WeightCache
from player_gear import PlayerGear
from reference_calibrate import CONTROLS
from variants import MarketCatalog


class Fights:
    def score(self, request):
        p = request["raid"]["parties"][0]["players"][0]
        ids = [row.get("id",0) for row in p["equipment"]["items"]]
        dps = 10 + sum({0:0,1:3,2:7,3:19}[i] for i in ids)
        return [dps] * request["simOptions"]["iterations"]


class Picker(unittest.TestCase):
    def setUp(self):
        with gzip.open(CONTROLS) as f:
            self.p = json.load(f)["mage-fire"]
        p = self.p["raid"]["parties"][0]["players"][0]
        p["equipment"]["items"] = [{} for _ in range(17)]
        p["equipment"]["items"][10] = {"id":1,"enchant":22}
        self.catalog = MarketCatalog([dict(id=i,name=str(i),type=11,scalingOptions={"0":{}},unique=True)
                                      for i in (1,2,3)],[],[dict(effectId=22,type=11)])
        self.book = Buyouts([dict(id=i+9,item={"id":i},quantity=1,buyout=c)
                             for i,c in ((2,10000),(3,40000))],self.catalog.resolve)

    def test_shared_budget_independent_winners_and_receipts(self):
        result = run(Fights(),self.p,self.catalog,self.book,1,40000,slots=[10,11],mode="full",iterations=2)
        self.assertTrue(result["domainExhausted"])
        self.assertEqual(result["bestDps"]["gain"],19)
        self.assertEqual(result["bestValue"]["gainPerGold"],7)
        self.assertEqual(result["bestDps"]["purchases"],[dict(id=12,name="3",copper=40000,quantity=1)])
        self.assertEqual(result["bestValue"]["purchases"][0]["id"],11)
        self.assertEqual(result["simulationFights"],result["scored"]*2)

    def test_every_raw_stat_at_both_steps_and_seeds_with_private_cache(self):
        with TemporaryDirectory() as state:
            jobs=Jobs(state)
            jobs.initialize()
            cache=WeightCache(jobs,"alice","release-1")
            def search(budget):
                return run(Fights(),self.p,self.catalog,self.book,1,budget,[10],"full",2,weight_cache=cache)
            first=search(40000)
            self.assertEqual(len(first["weights"]),78)
            self.assertEqual(first["weightFights"],7584)
            self.assertEqual(len({(r["stat"],r["step"]) for r in first["weights"]}),78)
            self.assertTrue(all(r["pairedFights"]==96 and len(r["ranges"])==2 for r in first["weights"]))
            again=search(0)
            self.assertTrue(again["weightsReused"])
            self.assertEqual(again["weightFights"],0)
            self.assertEqual(again["weights"],first["weights"])
            for owner,release in (("bob","release-1"),("alice","release-2")):
                self.assertIsNone(WeightCache(jobs,owner,release).get_weights(first["weightProfile"]))
            self.p["encounter"]["duration"] += 1
            self.assertFalse(search(0)["weightsReused"])

    def test_enchant_must_exist_and_fit_the_owned_item(self):
        self.p["raid"]["parties"][0]["players"][0]["equipment"]["items"][10]["enchant"]=96001
        with self.assertRaisesRegex(ValueError,"Invalid enchant"):
            PlayerGear(self.p,self.catalog)
        self.catalog.enchants[96001]=[dict(type=13,enchantType=1)]
        with self.assertRaisesRegex(ValueError,"Invalid enchant"):
            PlayerGear(self.p,self.catalog)

    def test_free_gear_and_faction(self):
        result = run(Fights(),self.p,self.catalog,self.book,3,0,[10,11],"full",2)
        self.assertIsNone(result["bestValue"])
        self.assertEqual(result["bestDps"]["copper"],0)
        with self.assertRaisesRegex(ValueError,"faction"):
            run(Fights(),self.p,self.catalog,self.book,2,100)
        mage = PlayerGear(self.p,self.catalog)
        self.assertFalse(mage.eligible_slots(dict(type=1,armorType=4)))
        self.assertEqual(mage.eligible_slots(dict(type=13,weaponType=8,handType=4)),(14,))
