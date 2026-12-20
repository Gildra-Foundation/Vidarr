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
        self.assertEqual(new["auctions"],original["auctions"])
        self.assertEqual(new["commodities"],self.data["111/commodities"])
        self.assertNotEqual(self.market.price_digest,digest)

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
