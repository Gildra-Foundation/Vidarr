from tempfile import TemporaryDirectory
import unittest

from live_market import price_expiry
from market_jobs import Jobs


class Persistence(unittest.TestCase):
    def test_native_index_reuses_pinned_bytes_after_resume(self):
        import json
        import time
        with TemporaryDirectory() as path:
            jobs = Jobs(path, "v1")
            jobs.initialize()
            job = jobs.add("owner", dict(source="market", slots=[1]))
            self.assertEqual(jobs.take(), job)
            snap = dict(auctions=[{"id": 29}], faction=1)
            raw = jobs.pin(job, snap, time.time()+60, "v1")
            self.assertEqual(raw, jobs.pinned_bytes(job))
            self.assertEqual(json.loads(raw), snap)
            self.assertEqual(jobs.pinned(job), snap)
            self.assertIsNone(jobs.pinned_bytes("absent"))
            with self.assertRaises(TimeoutError):
                Jobs(path, "v2").pinned_bytes(job)

    def test_missing_market_rows_are_not_zero_prices(self):
        from live_market import LiveMarket
        from email.utils import formatdate
        with TemporaryDirectory() as path:
            market = LiveMarket(path)
            market.houses = lambda: {112: {"faction": 3}}
            stamp = {"Last-Modified": formatdate(usegmt=True)}
            market.get = lambda key: ({"id": 112}, stamp)
            with self.assertRaisesRegex(ValueError, "Auction listings unavailable"):
                market.snapshot(112)
            market.get = lambda key: ({"id": 112, "auctions": []} if key=="112" else {"_links": {}}, stamp)
            with self.assertRaisesRegex(ValueError, "Enhancement prices unavailable"):
                market.snapshot(112, True)
            self.assertFalse(market.snapshot_path(112, True).exists())
            self.assertEqual(market.snapshot(112)["auctions"], [])


    def test_full_reuses_only_exhausted_private_loot(self):
        for size,exhausted,expected in [(24,True,"done"),(25,True,"queued"),(3,False,"queued")]:
            with TemporaryDirectory() as path:
                jobs=Jobs(path,"release")
                jobs.initialize()
                body=dict(source="loot",mode="quick",slots=[5])
                job=jobs.add("alice",body)
                jobs.take()
                jobs.checkpoint(job,dict(mode="quick",stage="done",revision="release",expiresAt=9999999999,directSearch=True,iterations=750,
                    domainSize=str(size),domainExhausted=exhausted,scored=size,bestDps={"gain":4},bestValue=None))
                jobs.finish(job,"done")
                full=dict(body,mode="full")
                result=jobs.get(jobs.add("alice",full),"alice")
                self.assertEqual(result["state"],expected)
                if expected=="done":
                    self.assertEqual(result["mode"],"full")
                    self.assertEqual(result["quickComparison"]["bestDps"],result["bestDps"])
                self.assertEqual(jobs.get(jobs.add("bob",full),"bob")["state"],"queued")

    def test_exact_private_loot_replay_with_expiry(self):
        import time
        with TemporaryDirectory() as path:
            jobs=Jobs(path,"release")
            jobs.initialize()
            body=dict(source="loot",slots=[5],profile={"id":7})
            original=jobs.add("alice",body)
            self.assertTrue(jobs.wake.is_set())
            self.assertEqual(jobs.take(),original)
            jobs.checkpoint(original,dict(stage="done",revision="release",expiresAt=time.time()+180,bestDps={"gain":4}))
            jobs.finish(original,"done")
            replay=jobs.add("alice",body)
            self.assertNotEqual(replay,original)
            self.assertTrue(jobs.get(replay,"alice")["resultReused"])
            self.assertEqual(jobs.get(replay,"alice")["bestDps"],{"gain":4})
            self.assertIsNone(jobs.get(replay,"bob"))
            for owner,request in [("bob",body),("alice",dict(body,slots=[6])),
                                  ("alice",dict(body,source="combined")),("alice",dict(body,profile={"id":8}))]:
                job=jobs.add(owner,request)
                self.assertEqual(jobs.get(job,owner)["state"],"queued")
                jobs.stop(job,owner)
            newer=Jobs(path,"new")
            job=newer.add("alice",body)
            self.assertEqual(newer.get(job,"alice")["state"],"queued")
            newer.stop(job,"alice")
            with jobs.connect() as db:
                db.execute("UPDATE completed_loot SET until=0")
            self.assertEqual(jobs.get(jobs.add("alice",body),"alice")["state"],"queued")

    def test_market_replay_requires_same_fresh_file_and_faction(self):
        import time,os
        from live_market import LiveMarket
        from email.utils import formatdate
        with TemporaryDirectory() as path:
            jobs=Jobs(path,"release")
            jobs.initialize()
            market=LiveMarket(path)
            market.houses=lambda:{111:{"faction":1}}
            market.get=lambda house:({"id":111,"auctions":[]},{"Last-Modified":formatdate(usegmt=True)})
            snap=market.snapshot(111)
            self.assertEqual(market.recent_digest(111,False),market.price_digest)
            self.assertEqual(market.snapshot(111),snap)
            body=dict(source="combined",house=111,houseFaction=1,houseUntil=time.time()+180)
            original=jobs.add("alice",body)
            self.assertEqual(jobs.take(),original)
            jobs.checkpoint(original,dict(stage="done",revision="release",expiresAt=time.time()+180))
            jobs.finish(original,"done",prices=market.price_digest)
            def run(**patch):
                job=jobs.add("alice",dict(body,**patch))
                state=jobs.get(job,"alice")["state"]
                jobs.stop(job,"alice")
                return state
            self.assertEqual(run(houseUntil=time.time()+150),"done")
            self.assertEqual(run(houseFaction=2),"queued")
            self.assertEqual(run(enhanced=True),"queued")
            file=market.snapshot_path(111,False)
            os.utime(file,(0,0))
            self.assertEqual(run(),"queued")
            file.write_bytes(b"updated snapshot")
            self.assertEqual(run(),"queued")

    def test_isolation_queue_cancel_and_recovery(self):
        with TemporaryDirectory() as path:
            jobs=Jobs(path)
            jobs.initialize()
            first=jobs.add("alice",{"profile":{"name":"private"}})
            with self.assertRaises(OverflowError):
                jobs.add("alice",{})
            second=jobs.add("bob",{})
            self.assertEqual(jobs.latest("alice"),first)
            self.assertIsNone(jobs.latest("visitor"))
            self.assertEqual(jobs.get(second,"bob")["ahead"],1)
            self.assertIsNone(jobs.get(first,"bob"))
            jobs.stop(first,"bob")
            self.assertEqual(jobs.take(),first)
            report=dict(bestDps={"gain":14},bestValue={"gainPerGold":0.1})
            jobs.checkpoint(first,report)
            jobs.initialize()
            result=jobs.get(first,"alice")
            self.assertEqual(result["state"],"interrupted")
            self.assertEqual(result["bestValue"],report["bestValue"])
            self.assertNotIn("profile",result)
            self.assertEqual(jobs.take(),second)
            jobs.stop(second,"bob")
            with self.assertRaises(InterruptedError):
                jobs.checkpoint(second,report)
            jobs.finish(second,"done")
            self.assertEqual(jobs.get(second,"bob")["state"],"cancelled")
            with jobs.connect() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs WHERE input IS NOT NULL").fetchone()[0],0)

    def test_drain_finishes_active_work_and_hands_queue_to_next_revision(self):
        with TemporaryDirectory() as path:
            current=Jobs(path,"old")
            current.initialize()
            first=current.add("alice",{})
            self.assertEqual(current.take(),first)
            with current.connect() as db:
                db.execute("INSERT INTO drain VALUES ('old')")
            following=current.add("bob",{})
            current.finish(first,"done")
            self.assertIsNone(current.take())
            next_release=Jobs(path,"new")
            next_release.initialize()
            self.assertEqual(next_release.take(),following)
            self.assertEqual(next_release.get(first,"alice")["state"],"done")
            next_release.finish(following,"done")
            restored=Jobs(path,"old")
            restored.initialize()
            third=restored.add("charlie",{})
            self.assertEqual(restored.take(),third)

    def test_prices_expire_relative_to_publication(self):
        self.assertEqual(price_expiry("Thu, 01 Jan 1970 01:00:00 GMT"),3*3600)


class Saved(unittest.TestCase):
    def test_owner_and_removal(self):
        with TemporaryDirectory() as path:
            jobs=Jobs(path)
            jobs.initialize()
            job=jobs.add("alice",{})
            with self.assertRaises(ValueError):
                jobs.library("alice",job,"pending")
            jobs.take()
            jobs.checkpoint(job,dict(profileKey="profile",bestDps={"gain":1},private="hidden"))
            jobs.finish(job,"done")
            self.assertEqual(len(jobs.library("alice",job,"A")),1)
            self.assertNotIn("private",jobs.library("alice")[0])
            self.assertEqual(jobs.library("bob"),[])
            with self.assertRaises(ValueError):
                jobs.library("bob",job)
            self.assertEqual(jobs.library("alice",job),[])

class Dispatch(unittest.TestCase):
    def test_short_priority_is_bounded_and_displayed(self):
        with TemporaryDirectory() as path:
            q=Jobs(path,"v1")
            q.initialize()
            big=q.add("a",dict(slots=[1,2,3],mode="full"))
            small=q.add("b",dict(slots=[1],mode="quick"))
            self.assertEqual(q.get(big,"a")["ahead"],1)
            self.assertEqual(q.take(),small)
            q.finish(small,"done")
            with q.connect() as db:
                db.execute("UPDATE jobs SET created=created-50")
            q.add("c",dict(slots=[1],mode="quick"))
            self.assertEqual(q.take(),big)

    def test_pinned_loot_restart_once(self):
        import time
        with TemporaryDirectory() as path:
            q=Jobs(path,"v1")
            q.initialize()
            job=q.add("a",dict(source="loot"))
            q.take()
            q.pin(job,{},time.time()+60,"v1")
            q.checkpoint(job,dict(earlyCursor=2))
            q.initialize()
            self.assertEqual(q.take(),job)
            self.assertEqual(q.get(job,"a")["earlyCursor"],2)
            q.initialize()
            self.assertEqual(q.get(job,"a")["state"],"interrupted")

    def test_market_refresh_checks_both_leaders_and_commodities(self):
        from market_jobs import purchases_current
        row=dict(id=5,item={"id":7},quantity=2,buyout=8)
        product=dict(id=5,item={"id":9},quantity=1,unit_price=4)
        snap=dict(auctions=[row],commodities=[product])
        result=dict(bestDps=dict(purchases=[dict(id=5)]),bestValue=dict(purchases=[dict(id=5,enhancement=True)]))
        self.assertTrue(purchases_current(result,snap,dict(snap,auctions=[dict(row,id=99),row])))
        for field,items in [("auctions",[]),("auctions",[dict(row,buyout=9)]),
                            ("auctions",[dict(row,item={"id":8})]),("commodities",[]),
                            ("commodities",[dict(product,quantity=2)])]:
            self.assertFalse(purchases_current(result,snap,{**snap,field:items}))

    def test_completed_results_do_not_wait_for_compute_capacity(self):
        import time
        with TemporaryDirectory() as path:
            q=Jobs(path,"v1")
            q.initialize()
            body=dict(source="loot",slots=[1])
            job=q.add("a",body)
            q.take()
            q.checkpoint(job,dict(stage="done",expiresAt=time.time()+180,revision="v1"))
            q.finish(job,"done")
            for i in range(12):
                q.add(str(i),body)
            with self.assertRaises(OverflowError):
                q.add("a",dict(body,slots=[2]))
            self.assertTrue(q.get(q.add("a",body),"a")["resultReused"])

    def test_running_enumeration_yields_once_without_losing_cursor(self):
        import time
        with TemporaryDirectory() as path:
            q=Jobs(path,"v1")
            q.initialize()
            big=q.add("a",dict(mode="full",source="loot"))
            q.take()
            q.pin(big,{"faction":3},time.time()+300,"v1")
            q.checkpoint(big,dict(cursor="108",earlyCursor=30))
            with q.connect() as db:
                db.execute("UPDATE jobs SET created=created-100")
            self.assertFalse(q.yield_turn(big))
            small=q.add("b",dict(mode="quick",slots=[1]))
            self.assertTrue(q.yield_turn(big))
            self.assertEqual(q.get(big,"a")["ahead"],1)
            q.finish(big,"error")
            self.assertEqual(q.take(),small)
            q.finish(small,"done")
            self.assertEqual(q.take(),big)
            self.assertEqual(q.get(big,"a")["cursor"],"108")
            self.assertEqual(q.pinned(big),{"faction":3})


class RotationPair(unittest.TestCase):
    def test_select_value_from_owner_receipt(self):
        import json
        with TemporaryDirectory() as path:
            jobs = Jobs(path, "v1")
            jobs.initialize()
            body = dict(comparisonKey="Fury", source="market")
            ids = []
            for index in range(2):
                job = jobs.add("owner", dict(body, index=index))
                self.assertEqual(jobs.take(), job)
                jobs.checkpoint(job, dict(comparisonKey="Fury", revision="v1",
                    bestDps=dict(changes=[index]), bestValue=dict(changes=[9]) if index else None))
                jobs.finish(job, "done")
                ids.append(job)
            first, second = ids
            value = dict(id=second, goal="bestValue")
            for invalid in [dict(value, id=first), dict(value, changes=[]), dict(value, goal="native"),
                            dict(value, id=[]), {}, None]:
                with self.assertRaises(ValueError):
                    jobs.compare_rotations("owner", body, [second, invalid])
            with self.assertRaises(ValueError):
                jobs.compare_rotations("owner", body, [value, value])
            with self.assertRaises(ValueError):
                jobs.compare_rotations("other", body, [first, value])
            for refs, expected in [([first, value], [[0], [9]]), ([value, second], [[9], [1]]),
                                   (ids, [[0], [1]])]:
                replay = jobs.compare_rotations("owner", body, refs)
                self.assertEqual(jobs.take(), replay)
                with jobs.connect() as db:
                    payload = db.execute("SELECT input FROM jobs WHERE id=?", (replay,)).fetchone()[0]
                self.assertEqual([x["changes"] for x in json.loads(payload)["rotationPair"]], expected)
                jobs.finish(replay, "done")

    def test_receipt_ownership_revision_and_latest(self):
        with TemporaryDirectory() as path:
            jobs = Jobs(path, "v1")
            jobs.initialize()
            body = dict(comparisonKey="Fury", source="loot")
            pair = []
            for key in ["Fury", "Fury", "Fire"]:
                job = jobs.add("owner", dict(body, comparisonKey=key, index=len(pair)))
                self.assertEqual(jobs.take(), job)
                jobs.checkpoint(job, dict(comparisonKey=key, revision="v1", bestDps=dict(changes=[])))
                jobs.finish(job, "done")
                pair.append(job)
            for ids in [[], pair, pair[1:], [pair[0]]*2]:
                with self.assertRaises(ValueError):
                    jobs.compare_rotations("owner", body, ids)
            with self.assertRaises(ValueError):
                jobs.compare_rotations("other", body, pair[:2])
            with self.assertRaises(ValueError):
                Jobs(path, "v2").compare_rotations("owner", body, pair[:2])
            replay = jobs.compare_rotations("owner", body, pair[:2])
            with self.assertRaises(OverflowError):
                jobs.compare_rotations("owner", body, pair[:2])
            self.assertEqual(jobs.take(), replay)
            self.assertEqual(jobs.latest("owner"), pair[-1])
            jobs.finish(replay, "done")
            self.assertIsNone(jobs.get(replay, "other"))
            self.assertEqual(jobs.latest("owner"), pair[-1])
            with self.assertRaises(ValueError):
                jobs.library("owner", replay, "Not a search")
