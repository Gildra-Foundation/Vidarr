"""Differential checks against the independent Python search, including exact order."""
from random import Random
import unittest

import gear_core
from improvements import market_book
from market_jobs import demos
from market_search import domains, import_request, quick_baskets
from player_gear import PlayerGear
from stat_corners import Corners
from stat_curves import Curve
from variants import MarketCatalog


def market(seed, budget, enhanced=False):
    rng = Random(seed)
    q = import_request(demos()["warrior-fury"])
    q["raid"]["parties"][0]["players"][0]["equipment"]["items"] = [{} for _ in range(17)]
    records, lots = [], []
    for i in range(1, 49):
        kind = (11, 13, 5, 7)[i % 4]
        item = dict(id=i, type=kind, name=str(i), unique=i % 5 == 0,
                    limitCategory=1 if i % 7 == 0 else 0,
                    setId=1 if i % 11 == 0 else 0,
                    scalingOptions={"0": dict(ilvl=i, stats={0:rng.randrange(24),1:rng.randrange(35)})})
        if kind == 13:
            item.update(weaponType=1, handType=4 if i % 3 == 0 else 2)
            item["scalingOptions"]["0"]["unroundedDps"] = rng.random()*30
        records.append(item)
        lots.append(dict(id=100+i, item={"id":i}, quantity=1+i%2, buyout=rng.randrange(1, 28)))
    cat = MarketCatalog(records, [], [dict(effectId=8491,type=5,extraTypes=[7],stats=[3,9])])
    book = market_book(dict(auctions=lots, commodities=[
        dict(id=600,item={"id":252488},unit_price=3,quantity=1),
        dict(id=601,item={"id":252488},unit_price=6,quantity=1)]), cat, enhanced)
    player = PlayerGear(q, cat)
    from player_gear import Worn
    player.owned.update([Worn(4), Worn(8), Worn(1), Worn(2, 0, 8491)])
    book.drops[Worn(12).variant] = [{}]
    opts = domains(player, book, [4,6,10,11,14,15], budget)
    return player, book, opts


@unittest.skipUnless(gear_core.library(), "Build libgear.so to test native selection")
class KernelTests(unittest.TestCase):
    def test_preview_equivalence(self):
        for seed in range(16):
            budget = (0, 8, 24, 57)[seed % 4]
            player, book, opts = market(seed, budget, seed%3==0)
            engine = gear_core.build(player, book, opts, budget)
            self.assertIsNotNone(engine)
            curve = Curve(1, ((0,0),(8,12),(30,14),(70,14)), ("rising","diminishing","plateau"))
            surface = Corners(((0,0,80),(1,0,70)), (100.,142.,190.,255.), (curve,))
            for model in (None, surface):
                weights, hands, limit = {0:.67, 1:.75}, {14:2.,15:.5}, 11+seed
                actual = engine.quick(opts, weights, hands, limit, model)
                expected = quick_baskets(player, book, opts, weights, budget, limit, hands, model)
                self.assertEqual(expected, actual, (seed, bool(model)))
