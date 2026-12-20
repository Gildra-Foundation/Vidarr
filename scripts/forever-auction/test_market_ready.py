from email.utils import formatdate
import os
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from live_market import LiveMarket, fetch, price_expiry


class Prices(unittest.TestCase):
    def setUp(self):
        state=TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.market=LiveMarket(state.name)
        self.market.houses=lambda: {111:dict(faction=1)}
        self.stamp=formatdate(time.time()-300,usegmt=True)
        self.data={"111":[dict(id=1)],"111/commodities":[dict(id=2)]}
        self.calls=[]
        self.market.get=self.get

    def get(self,path,since=None):
        self.calls.append((path,since))
        if path not in self.data:
            self.assertTrue(since)
            return None,{}
        return dict(id=111,auctions=self.data[path]),{"Last-Modified":self.stamp}

    def age(self,enhanced=False):
        os.utime(self.market.snapshot_path(111,enhanced),(0,0))
        self.calls.clear()

    def test_not_modified_and_independent_enhancement_prices(self):
        original=self.market.snapshot(111,True)
        digest=self.market.price_digest
        self.age(True)
        self.data.clear()
        self.assertEqual(self.market.snapshot(111,True),original)
        self.assertEqual(self.calls,[("111",self.stamp),("111/commodities",self.stamp)])
        self.assertEqual(self.market.recent_digest(111,True),digest)
        self.age(True)
        self.data["111/commodities"]=[dict(id=7)]
        new=self.market.snapshot(111,True)
        self.assertEqual(new["updated"],original["updated"])
        self.assertEqual(new["auctions"],original["auctions"])
        self.assertEqual(new["commodities"],self.data["111/commodities"])
        self.assertNotEqual(self.market.price_digest,digest)
        self.age(True)
        self.data={"111":[dict(id=13)]}
        self.stamp=formatdate(usegmt=True)
        changed=self.market.snapshot(111,True)
        self.assertEqual(changed["updated"],self.stamp)
        self.assertEqual(changed["commodityUpdated"],original["commodityUpdated"])
        self.assertEqual(changed["commodities"],new["commodities"])

    def test_same_document_keeps_digest_even_if_server_ignores_validator(self):
        self.market.snapshot(111)
        digest=self.market.price_digest
        self.age()
        self.market.snapshot(111)
        self.assertEqual(digest,self.market.price_digest)

    def test_old_or_future_not_usable_and_304_cannot_extend_price_age(self):
        self.market.snapshot(111)
        self.age()
        self.data.clear()
        self.assertAlmostEqual(price_expiry(self.stamp)-time.time(),6900,delta=4)
        with patch("live_market.time.time",return_value=time.time()+7200):
            with self.assertRaises(ValueError):
                self.market.snapshot(111)
        self.data["111"]=[]
        self.stamp=formatdate(time.time()+600,usegmt=True)
        with self.assertRaises(ValueError):
            self.market.snapshot(111)
        self.assertIsNone(self.market.recent_digest(111,False))

    def test_corruption_and_wrong_house_cannot_seed_a_validator(self):
        self.market.snapshot(111)
        path=self.market.snapshot_path(111,False)
        path.write_bytes(b"bad")
        self.market.snapshot(111)
        self.assertEqual(self.calls[-1],("111",None))
        self.market.houses=lambda: {113:dict(faction=2)}
        path.replace(self.market.snapshot_path(113,False))
        self.data["113"]=[]
        with self.assertRaises(ValueError):
            self.market.snapshot(113)
        self.assertEqual(self.calls[-1],("113",None))

    def test_http_errors_other_than_304_propagate(self):
        for status in (304,429,503):
            error=HTTPError("https://example.test",status,"test",{},None)
            with patch("live_market.urlopen",side_effect=error):
                if status==304:
                    self.assertIsNone(fetch("https://example.test",{})[0])
                else:
                    with self.assertRaises(HTTPError):
                        fetch("https://example.test",{})


class Standby(unittest.TestCase):
    def test_hot_scope_has_no_profile_and_expires_without_a_new_search(self):
        from market_jobs import HotMarkets
        hot=HotMarkets()
        with patch("market_jobs.raid_engine.required",return_value=False):
            hot.visit(dict(house=111,source="market",profile="private"),0)
            hot.visit(dict(house=111,source="market",profile="another"),1)
            hot.visit(dict(house=None,source="loot"),2)
        self.assertEqual(hot.due(3),(111,False,False))
        self.assertIsNone(hot.due(4))
        self.assertEqual(hot.due(184),(111,False,False))
        self.assertIsNone(hot.due(1802))

    def test_native_book_scoped_by_house_mode_catalog_digest_and_age(self):
        from market_jobs import MarketShelf
        with TemporaryDirectory() as state:
            market=LiveMarket(state)
            market.houses=lambda:{111:dict(faction=1)}
            stamp=formatdate(usegmt=True)
            market.get=lambda *args: (dict(id=111,auctions=[]),{"Last-Modified":stamp})
            shelf=MarketShelf(market,("base","raid"))
            key=(111,False,False)
            with patch("market_jobs.market_book",return_value=object()) as index:
                shelf.refresh(key)
                shelf.refresh(key)
                self.assertEqual(index.call_count,1)
                self.assertIsNone(shelf.take((111,True,False)))
                self.assertIsNone(shelf.take((111,False,True)))
                self.assertIsNone(shelf.take((113,False,False)))
                row=shelf.take(key)
                self.assertIs(row.book,index.return_value)
                self.assertIsNone(shelf.take(key))
                shelf.refresh(key)
                os.utime(market.snapshot_path(111,False),(0,0))
                self.assertIsNone(shelf.take(key))
                shelf.refresh(key)
                market.snapshot_path(111,False).write_bytes(b"other")
                self.assertIsNone(shelf.take(key))

    def test_slow_background_refresh_yields_to_queued_search(self):
        import subprocess
        import sys
        from market_jobs import Jobs,refresh_standby
        with TemporaryDirectory() as state:
            jobs=Jobs(state)
            jobs.wake.set()
            with subprocess.Popen([sys.executable,"-c","import time; time.sleep(20)"],
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
                self.assertIsNone(refresh_standby(jobs,proc,(111,False,False)))
                self.assertIsNotNone(proc.poll())

    def test_next_check_follows_disk_age_not_standby_birth(self):
        from market_jobs import HotMarkets
        with TemporaryDirectory() as state:
            path=LiveMarket(state).snapshot_path(111,False)
            path.touch()
            os.utime(path,(0,time.time()-170))
            hot=HotMarkets()
            now=time.monotonic()
            with patch("market_jobs.raid_engine.required",return_value=False):
                hot.visit(dict(house=111),now)
            key=hot.due(now)
            hot.checked(key,path,True)
            self.assertIsNone(hot.due(now+8))
            self.assertEqual(hot.due(now+12),key)


class Reprice(unittest.TestCase):
    def scenario(self,new_rows,churn=False):
        from contextlib import nullcontext
        from pathlib import Path
        import market_jobs as m
        import test_market_search
        from test_precalibration import Counter
        fixture=test_market_search.Picker()
        fixture.setUp()
        state=TemporaryDirectory()
        self.addCleanup(state.cleanup)
        root=Path(state.name)
        (root/"REVISION").write_text("v1")
        jobs=m.Jobs(root,"v1")
        jobs.initialize()
        body=dict(house=111,source="market",budget=40000,mode="full",slots=[10,11],profile=fixture.p)
        job=jobs.add("customer",body)
        self.assertEqual(jobs.take(),job)
        first=[(2,10000),(3,40000)]
        def snapshot(rows):
            return dict(updated=formatdate(usegmt=True),house=111,region="eu",ruleset=2,
                        auctions=[dict(id=i+9,item={"id":i},quantity=1,buyout=c) for i,c in rows])
        class Latest:
            calls=0
            def houses(self):
                return {111:dict(faction=1)}
            def recent_digest(self,*args):
                return None
            def snapshot(self,*args):
                self.calls+=1
                self.price_digest=str(self.calls)
                return snapshot(first if self.calls==1 or (churn and self.calls>2) else new_rows)
        provider=Latest()
        engine=Counter()
        spent=[]
        def execute(*args,**kwargs):
            kwargs.pop("set_bundle")
            before=engine.done
            result=real_run(*args,**kwargs)
            spent.append(engine.done-before)
            return result
        real_run=m.run
        with (patch.dict(os.environ,FOREVER_STATE=str(root)),patch.object(m,"HERE",root),
              patch.object(m,"LiveMarket",return_value=provider),patch.object(m,"effect_revision",return_value=None),
              patch.object(m,"combat_source",return_value=(None,m.WeightCache(jobs,"customer","v1"))),
              patch.object(m,"CombatPool",return_value=nullcontext(engine)),patch.object(m,"run",side_effect=execute)):
            m.work(job,(fixture.catalog,fixture.catalog))
        return jobs.get(job,"customer"),spent

    def test_repricing_reranks_both_and_measures_newly_affordable_pair(self):
        result,spent=self.scenario([(2,10000),(3,20000)])
        self.assertEqual(result["state"],"done",result.get("reason"))
        self.assertTrue(result["repriced"])
        self.assertEqual(result["bestValue"]["purchases"][0]["id"],12)
        self.assertEqual(result["bestDps"]["copper"],30000)
        self.assertGreater(spent[0],0)
        # The newly affordable pair needs a new measurement, old singles do not.
        self.assertGreater(spent[1],0)
        self.assertLess(spent[1],spent[0])
        self.assertEqual(result["simulationFights"],sum(spent))

    def test_same_gear_new_price_reuses_every_measurement(self):
        result,spent=self.scenario([(2,15000),(3,40000)])
        self.assertEqual(result["state"],"done",result.get("reason"))
        self.assertEqual(result["bestDps"]["copper"],40000)
        self.assertEqual(result["bestValue"]["copper"],40000)
        self.assertEqual(spent[1],0)

    def test_sold_or_unaffordable_lot_cannot_win(self):
        for rows in ([(2,10000)],[(2,10000),(3,40001)]):
            result,spent=self.scenario(rows)
            self.assertEqual(result["state"],"done",result.get("reason"))
            for k in ("bestDps","bestValue"):
                self.assertEqual(result[k]["copper"],10000)
            self.assertEqual(spent[1],0)

    def test_continuous_churn_is_bounded_and_does_not_publish_stale_winners(self):
        result,spent=self.scenario([(2,10000)],churn=True)
        self.assertEqual(result["state"],"error")
        self.assertEqual(len(spent),2)
        self.assertNotIn("bestDps",result)

    def test_reprice_replaces_snapshot_and_cursor_atomically_and_honors_cancel(self):
        from market_jobs import Jobs
        with TemporaryDirectory() as state:
            jobs=Jobs(state,"v1")
            jobs.initialize()
            job=jobs.add("alice",dict(source="market"))
            self.assertEqual(jobs.take(),job)
            jobs.checkpoint(job,dict(cursor="100",earlyCursor="2",stage="simulate"))
            jobs.pin(job,dict(auctions=[1]),time.time()+300,"v1")
            reset=dict(stage="market",repriced=True)
            jobs.pin(job,dict(auctions=[2]),time.time()+300,"v1",reset=reset)
            self.assertNotIn("cursor",jobs.get(job,"alice"))
            jobs.stop(job,"alice")
            with self.assertRaises(InterruptedError):
                jobs.pin(job,dict(auctions=[3]),time.time()+300,"v1",reset=reset)
            resumed=jobs.resume("alice",job)
            self.assertTrue(jobs.get(resumed,"alice")["repriced"])
            self.assertEqual(jobs.pinned(resumed)["auctions"],[2])
