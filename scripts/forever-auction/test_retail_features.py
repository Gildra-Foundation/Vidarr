from copy import deepcopy
import gzip
import json
import tempfile
import time
import unittest

from auctions import Buyouts
from combat_batches import Battles, CombatPool, canonical, survivors
from encounters import apply, settings
from improvements import market_book
from market_jobs import Jobs, WeightCache, validate
from market_search import run
from player_gear import PlayerGear, Worn
from reference_calibrate import CONTROLS
from variants import MarketCatalog


class Combat:
    def score(self, req):
        worn = req["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        gain = sum({1:0,2:8,3:30,4:-50}.get(i.get("id"),0)+bool(i.get("enchant"))*7 for i in worn)
        return [(100+gain)*len(req["encounter"]["targets"])]*req["simOptions"]["iterations"]


class Parity(unittest.TestCase):
    def setUp(self):
        with gzip.open(CONTROLS) as f:
            self.p = json.load(f)["mage-fire"]
        self.items = [{} for _ in range(17)]
        self.p["raid"]["parties"][0]["players"][0]["equipment"]["items"] = self.items
        self.catalog = MarketCatalog([dict(id=i,name=str(i),type=11,scalingOptions={"0":{}}) for i in (1,2,3,4)],[])
        self.book = Buyouts([dict(id=100+i,item={"id":i},quantity=1,buyout=c)
                             for i,c in [(2,10000),(3,100000),(4,5000)]],self.catalog.resolve)

    def search(self,**kwargs):
        return run(Combat(),self.p,self.catalog,self.book,1,110000,[10,11],**kwargs)

    def test_quick_keeps_both_objectives_full_never_screens(self):
        # Exercise noisy screening above the 24-combination exact boundary.
        self.catalog = MarketCatalog([dict(id=i,name=str(i),type=11,scalingOptions={"0":{}}) for i in range(1,7)],[])
        self.book = Buyouts([dict(id=100+i,item={"id":i},quantity=1,buyout=c)
                             for i,c in [(2,10000),(3,100000),(4,5000),(5,3000),(6,2000)]],self.catalog.resolve)
        full = self.search(direct_small=True,mode="full")
        quick = self.search(direct_small=True,mode="quick")
        self.assertTrue(full["domainExhausted"])
        self.assertEqual(full["cut32"]+full["cut100"],0)
        self.assertGreater(quick["cut32"],0)
        self.assertFalse(quick["domainExhausted"])
        self.assertEqual(quick["visited"],quick["scored"]+quick["cut32"]+quick["cut100"])
        self.assertEqual(full["bestDps"]["gain"],38)
        self.assertEqual(full["bestValue"]["gainPerGold"],8)
        for key in ("bestDps","bestValue"):
            self.assertEqual(quick[key],full[key])
        self.assertLess(full["simulationFights"],full["scored"]*750)

    def test_uncertain_maximum_cannot_hide_a_confirmed_winner(self):
        class Spiky(Combat):
            def score(self, req):
                samples = super().score(req)
                if samples[0] == 130:
                    return [100]*(len(samples)-1)+[100+len(samples)*100]
                return samples
        result = run(Spiky(),self.p,self.catalog,self.book,1,110000,[10],"full")
        for key in ("bestDps","bestValue"):
            self.assertEqual(result[key]["gain"],8)
            self.assertEqual(result[key]["copper"],10000)

    def test_keep_close_outcomes_and_protect_free_upgrades(self):
        rows=[(k,(c,())) for k,c in enumerate([0,100,1,3])]
        self.assertEqual(survivors(rows,[[n]*32 for n in (140,132,110,20)],[100]*750),rows[:3])

    def test_no_unsafe_slot_equivalence(self):
        g=[Worn()]*17
        g[10]=Worn(2)
        mirror=tuple(g[:10]+[g[11],g[10]]+g[12:])
        self.assertEqual(canonical(tuple(g),self.catalog),mirror)
        for key in ("itemEffects","setId","mobTypes","procRate","areaTypes"):
            self.catalog.items[2][key]=1
            self.assertEqual(canonical(tuple(g),self.catalog),tuple(g))
            del self.catalog.items[2][key]
        g[10]=Worn(2,0,41)
        self.assertEqual(canonical(tuple(g),self.catalog),tuple(g))

    def test_private_cache_and_resume_exact_cursor(self):
        with tempfile.TemporaryDirectory() as state:
            jobs=Jobs(state,"r")
            jobs.initialize()
            cache=WeightCache(jobs,"alice","r")
            cut={}
            def pause(x):
                if x["stage"]=="simulate" and x["visited"]>=3:
                    cut.update(deepcopy(x))
                    raise InterruptedError()
            with self.assertRaises(InterruptedError):
                self.search(mode="full",limit=3,publish=pause,weight_cache=cache)
            resumed=self.search(mode="full",limit=3,resume=cut,weight_cache=cache)
            fresh=self.search(mode="full",limit=3,weight_cache=cache)
            for k in ("bestDps","bestValue","scored","visited","cursor","unaffordable","quickComparison"):
                self.assertEqual(resumed[k],fresh[k])
            self.assertEqual(fresh["simulationFights"],0)
            for owner,release in (("alice","s"),("bob","r")):
                cold=self.search(mode="full",weight_cache=WeightCache(jobs,owner,release))
                self.assertGreater(cold["simulationFights"],0)
            self.assertGreater(self.search(mode="full",weight_cache=cache,seed=123)["simulationFights"],0)

    def test_pin_pause_ownership_expiry_and_restart(self):
        with tempfile.TemporaryDirectory() as state:
            jobs=Jobs(state,"release")
            jobs.initialize()
            job=jobs.add("me",dict(profile="private"))
            jobs.take()
            jobs.pin(job,dict(auctions=[1]),time.time()+60,"release")
            jobs.checkpoint(job,dict(cursor="50",elapsedSeconds=21600))
            jobs.initialize()
            self.assertTrue(jobs.get(job,"me")["canResume"])
            with self.assertRaises(ValueError):
                jobs.resume("other",job)
            new=jobs.resume("me",job)
            self.assertFalse(jobs.get(job,"me")["canResume"])
            self.assertEqual(jobs.pinned(new),dict(auctions=[1]))
            self.assertEqual(jobs.get(new,"me")["cursor"],"50")
            self.assertEqual(jobs.get(new,"me")["elapsedSeconds"],0)
            self.assertNotIn("profile",str(jobs.get(new,"me")))
            self.assertEqual(jobs.take(),new)
            jobs.stop(new,"me")
            jobs.finish(new,"error","worker exited")
            self.assertTrue(jobs.get(new,"me")["canResume"])
            with jobs.connect() as db:
                db.execute("UPDATE resume SET expiry=0")
            with self.assertRaises(ValueError):
                jobs.resume("me",new)
            jobs.cleanup()
            self.assertIsNone(jobs.pinned(new))

    def test_enhancements_on_owned_and_bought_gear_share_stock_and_budget(self):
        self.items[4]={"id":1}
        self.catalog.items[1]["type"]=5
        self.catalog.items[2]["type"]=7
        self.catalog.enchants[8491]=[dict(name="Forceful",effectId=8491,type=5,extraTypes=[7])]
        snap=dict(auctions=[dict(id=100,item={"id":2},quantity=1,buyout=100)],
                  commodities=[dict(id=101,item={"id":252488},unit_price=15,quantity=2),
                               dict(id=102,item={"id":16252},unit_price=1,quantity=1)])
        book=market_book(snap,self.catalog,True)
        self.assertNotIn(16252,book.improvements.effects)
        def search(budget):
            return run(Combat(),self.p,self.catalog,book,1,budget,[4,6],"full")
        winner=search(130)["bestDps"]
        self.assertEqual((winner["gain"],winner["copper"]),(22,130))
        self.assertEqual(sum(x["copper"] for x in winner["purchases"]),130)
        self.assertEqual(winner["purchases"][-1]["quantity"],2)
        self.assertEqual(search(129)["bestDps"]["gain"],15)
        self.assertEqual(search(15)["bestDps"]["gain"],7)
        snap["commodities"][0]["quantity"]=1
        book=market_book(snap,self.catalog,True)
        self.assertEqual(search(130)["bestDps"]["gain"],15)

    def test_compare_rescores_baseline_and_both_winners(self):
        original=deepcopy(self.p)
        primary,comparisons=settings(dict(encounter=dict(scenario="execute"),compareScenarios=[dict(scenario="aoe")]))
        self.assertEqual(apply(self.p["encounter"],primary)["executeProportion20"],1)
        result=self.search(mode="full",primary=primary,comparisons=comparisons)
        row=result["comparisons"][0]
        self.assertEqual((row["baselineDps"],row["bestDps"]["gain"],row["bestValue"]["gain"]),(500,190,40))
        self.assertEqual(original,self.p)
        for invalid in ([primary],[{"scenario":"aoe","targets":9}],[{"scenario":"aoe"}]*2):
            with self.assertRaises(ValueError):
                settings(dict(encounter=primary,compareScenarios=invalid))
        with self.assertRaisesRegex(ValueError,"full search"):
            validate(dict(house=111,budgetGold=1,mode="quick",enhanced=True),self.catalog,{111:{"faction":1}})


    def test_full_reports_quick_winners_even_when_preview_misses_the_best(self):
        for limit in (1, 3, 72):
            quick = self.search(mode="quick",limit=limit)
            full = self.search(mode="full",limit=limit)
            self.assertNotIn("quickComparison",quick)
            for key in ("bestDps","bestValue","scored"):
                self.assertEqual(full["quickComparison"][key],quick[key])
            if limit==1:
                self.assertLess(quick["bestDps"]["dps"],full["bestDps"]["dps"])
                self.assertIsNone(quick["bestValue"])

    def test_screening_continues_at_first_unused_seed_only_for_fixed_duration(self):
        class SeedStream(CombatPool):
            def score_many(self,requests):
                self.sizes = [r["simOptions"]["iterations"] for r in requests]
                return [list(range(int(r["simOptions"]["randomSeed"]),
                                   int(r["simOptions"]["randomSeed"])+r["simOptions"]["iterations"]))
                        for r in requests]

        for variation,expected in ((0,750),(5,882)):
            self.p["encounter"]["durationVariation"] = variation
            self.p["simOptions"] = dict(randomSeed="1701",iterations=750,useLabeledRands=True)
            player = PlayerGear(self.p,self.catalog)
            counts = dict(simulationFights=0,batches=0,cacheHits=0)
            battles = Battles(SeedStream(None),player,None,counts)
            for n in (32,100,750):
                self.assertEqual(battles.measure([player.original],n)[0],list(range(1701,1701+n)))
            self.assertEqual(battles.scorer.sizes,[325,325] if not variation else [750])
            self.assertEqual(counts["simulationFights"],expected)
            other = deepcopy(self.p["encounter"])
            other["duration"] += 5
            self.assertEqual(battles.measure([player.original],750,other)[0],list(range(1701,2451)))
            self.assertEqual(counts["simulationFights"],expected+750)
