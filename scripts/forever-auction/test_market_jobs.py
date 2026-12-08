from tempfile import TemporaryDirectory
import unittest

from live_market import price_expiry
from market_jobs import Jobs


class Persistence(unittest.TestCase):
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
        self.assertEqual(price_expiry("Thu, 01 Jan 1970 01:00:00 GMT"),7*3600)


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
