import gzip
from tempfile import TemporaryDirectory
import json
import unittest

from auctions import Buyouts
from market_search import WEAPON_FIELDS, run, shortlists, slopes, weapon_perturb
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

    def test_direct_search_preserves_winners_and_skips_calibration(self):
        for mode in ("full","quick"):
            def search(**kwargs):
                return run(Fights(),self.p,self.catalog,self.book,1,40000,[10,11],mode,150,**kwargs)
            original=search()
            stages=[]
            fast=search(direct_small=True,limit=int(original["domainSize"]),publish=lambda r: stages.append(r["stage"]))
            self.assertTrue(fast["directSearch"])
            self.assertNotIn("weights",stages)
            self.assertEqual(fast["weightFights"],0)
            for key in ("bestDps","bestValue","baselineDps","scored","quickComparison"):
                self.assertEqual(fast.get(key),original.get(key))
            self.assertEqual(search(direct_small=True,resume=fast)["bestDps"],fast["bestDps"])
            self.assertFalse(search(direct_small=True,limit=1)["directSearch"])
            self.assertFalse(search(direct_small=True,resume=original)["directSearch"])

    def test_quick_preview_only_contains_final_precision_winners(self):
        rows=[]
        result=run(Fights(),self.p,self.catalog,self.book,1,40000,[10,11],"quick",150,
                   direct_small=True,publish=lambda row:rows.append(dict(row)))
        partial=[row for row in rows if row.get("provisional")]
        self.assertTrue(partial)
        self.assertTrue(all(row["roundIterations"]==150 and row["earlyCursor"]==0 for row in partial))
        self.assertEqual(partial[-1]["provisional"]["bestDps"],result["bestDps"])
        self.assertNotIn("provisional",result)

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

    def test_weapon_dps_increment_and_shortlist_score_depend_on_equipped_hand(self):
        class WeaponFights:
            def score(self,request):
                p=request["raid"]["parties"][0]["players"][0]
                bonus=p.get("bonusStats",{}).get("pseudoStats",[0]*40)
                return [2*bonus[0]+bonus[1]/2+3*bonus[2]]*request["simOptions"]["iterations"]
        weights,rows=slopes(WeaponFights(),self.p,fields=WEAPON_FIELDS,add=weapon_perturb)
        self.assertEqual(weights,{0:2,1:.5,2:3})
        self.assertEqual(len(rows),6)
        self.assertNotIn("bonusStats",self.p["raid"]["parties"][0]["players"][0])
        from player_gear import Worn
        player=PlayerGear(self.p,self.catalog)
        self.catalog.items[4]=dict(id=4,type=13,scalingOptions={"0":{"unroundedDps":10}})
        self.book=Buyouts([dict(id=71,item={"id":4},quantity=1,buyout=111)],self.catalog.resolve)
        _,score=shortlists(player,self.book,{14:[Worn(),Worn(4)]},{},1000,{14:2,15:.5})
        self.assertEqual(score(14,Worn(4)),20)
        self.assertEqual(score(15,Worn(4)),5)

    def test_free_gear_and_faction(self):
        result = run(Fights(),self.p,self.catalog,self.book,3,0,[10,11],"full",2)
        self.assertIsNone(result["bestValue"])
        self.assertEqual(result["bestDps"]["copper"],0)
        with self.assertRaisesRegex(ValueError,"faction"):
            run(Fights(),self.p,self.catalog,self.book,2,100)
        mage = PlayerGear(self.p,self.catalog)
        self.assertFalse(mage.eligible_slots(dict(type=1,armorType=4)))
        self.assertEqual(mage.eligible_slots(dict(type=13,weaponType=8,handType=4)),(14,))

    def test_preview_cannot_clear_an_unselected_off_hand(self):
        class Hands:
            def score(self,request):
                gear=request["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                return [100 + (gear[14].get("id")==6)*300] * request["simOptions"]["iterations"]
        gear=self.p["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        gear[14:16]=[{"id":4},{"id":5}]
        for i,weapon,hand in [(4,9,1),(5,5,3),(6,8,4)]:
            self.catalog.items[i]=dict(id=i,name=str(i),type=13,weaponType=weapon,handType=hand,
                                       scalingOptions={"0":{"unroundedDps":i}})
        book=Buyouts([dict(id=101,item={"id":6},quantity=1,buyout=100)],self.catalog.resolve)
        for mode in ("quick","full"):
            with self.subTest(mode=mode):
                locked=run(Hands(),self.p,self.catalog,book,1,100,[14],mode,2)
                self.assertEqual(locked["bestDps"]["changes"],[])
                self.assertIsNone(locked["bestValue"])
                self.assertEqual(locked["scored"],1)
                if mode=="full":
                    self.assertTrue(locked["domainExhausted"])
                    self.assertEqual(locked["visited"],int(locked["domainSize"]))
                both=run(Hands(),self.p,self.catalog,book,1,100,[14,15],mode,2)
                self.assertEqual([x["slot"] for x in both["bestDps"]["changes"]],["MainHand","OffHand"])
                self.assertEqual(both["bestDps"]["gain"],300)

class PairSearch(unittest.TestCase):
    def test_slow_pair_beats_two_individual_losses(self):
        fixture=Picker()
        fixture.setUp()
        class Delayed:
            def score(self,request):
                ids={x.get("id") for x in request["raid"]["parties"][0]["players"][0]["equipment"]["items"]}
                n=request["simOptions"]["iterations"]
                if {2,3} <= ids:
                    return [1]*min(n,100)+[200]*max(0,n-100)
                return [80 if ids & {2,3} else 100]*n
        for budget in (0,40000,50000):
            def search(mode):
                return run(Delayed(),fixture.p,fixture.catalog,fixture.book,1,budget,[10,11],mode,750,direct_small=True)
            quick,full=search("quick"),search("full")
            self.assertEqual(quick["bestDps"],full["bestDps"])
            self.assertEqual(quick["bestDps"]["gain"]>0,budget==50000)

    def test_only_identical_target_fights_survive_gear_change(self):
        from combat_batches import Battles
        from copy import deepcopy
        fixture=Picker()
        fixture.setUp()
        with TemporaryDirectory() as state:
            jobs=Jobs(state)
            jobs.initialize()
            cache=WeightCache(jobs,"alice","release")
            player=PlayerGear(fixture.p,fixture.catalog)
            def hits(p):
                counts=dict(batches=0,simulationFights=0,cacheHits=0)
                Battles(Fights(),p,cache,counts).measure([player.original],10)
                return counts["cacheHits"]
            self.assertEqual(hits(player),0)
            changed=deepcopy(player)
            changed.request["raid"]["parties"][0]["players"][0]["equipment"]["items"][10]={"id":3}
            self.assertEqual(hits(changed),1)
            changed.request["encounter"]["duration"]=1234
            self.assertEqual(hits(changed),0)
