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

    def test_prices_expire_relative_to_publication(self):
        self.assertEqual(price_expiry("Thu, 01 Jan 1970 01:00:00 GMT"),7*3600)
