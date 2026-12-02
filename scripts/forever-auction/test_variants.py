from collections import Counter
import unittest

from auctions import Buyouts
from variants import MarketCatalog, Variant


class VariantReceipts(unittest.TestCase):
    def setUp(self):
        self.catalog = MarketCatalog([
            {"id": 12, "name": "Ring", "scalingOptions":{"0":{"randPropPoints":5,"stats":{"0":3}}},
             "randomSuffixOptions":[8,9]},
            {"id": 13, "name": "Boots", "scalingOptions":{"0":{}}},
        ], [{"id":8, "name":"of A","stats":[5000,-5000]}, {"id":9, "name":"of B"}])

    def test_receipts_match_the_equipped_variant(self):
        rows = [dict(id=i, item={"id":12,"bonus_lists":[s]}, buyout=c, quantity=q)
                for i,s,c,q in ((1,8,90,1), (2,9,47,1), (3,8,155,2))]
        rows.append(dict(id=4,item={"id":12,"bonus_lists":[8],"context":1},buyout=1,quantity=1))
        market = Buyouts(rows,self.catalog.resolve)
        a,b = Variant(12,8),Variant(12,9)
        self.assertEqual(market.quote(a,2),(155,(3,)))
        self.assertEqual(market.receipt({10:a,11:b},Counter(),137),(137,(1,2)))
        self.assertIsNone(market.receipt({10:a,11:b},Counter(),136))
        self.assertEqual(market.receipt({10:a,11:b},Counter({a:1}),47),(47,(2,)))
        self.assertEqual(market.counts, {"suffixBuyout":3,"unresolvedPayload":1})
        self.assertEqual(a.equipment(),{"id":12,"randomSuffix":8})
        self.assertEqual(self.catalog.raw_stats(a),{0:6,1:-3})

    def test_require_the_named_suffix_on_the_named_item(self):
        for fields in ({},{"bonus_lists":[True]}, {"bonus_lists":[8,9]}, {"bonus_lists":[111]},
                       {"bonus_lists":None}, {"modifiers": [{"type":28,"value":10}]}):
            self.assertIsNone(self.catalog.resolve({"id":12, **fields})[0])
        self.assertIsNone(self.catalog.resolve({"id":13,"bonus_lists":[8]})[0])
        self.assertEqual(self.catalog.resolve({"id":13})[0].equipment(),{"id":13})
