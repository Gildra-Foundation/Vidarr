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
    def test_whole_lot_prices_match_exact_receipts(self):
        from auctions import Lot
        player, book, opts = market(9, 100)
        engine = gear_core.build(player, book, opts, 100)
        rng = Random(8802)
        for budget in (0, 9, 50, 2**53-2):
            for _ in range(10):
                for i, item in enumerate(engine.items):
                    book.by_item[item.variant] = [
                        Lot(i*10+j, rng.choice([1, 5, 5, 10, 48, 2**55]), rng.choice([1, 1, 2, 20]))
                        for j in range(rng.randrange(7))]
                book.quote.cache_clear()
                for variant, (_, one, two) in engine._quotes(book, budget).items():
                    for n, actual in enumerate((one, two), start=1):
                        receipt = book.quote(variant, n)
                        self.assertEqual(actual, min(receipt[0], budget+1) if receipt else -1)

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

    def test_exact_windows_against_unpruned_cartesian_product(self):
        from itertools import product
        from math import prod
        for seed in range(8):
            budget = [0, 7, 17, 100][seed%4]
            player, book, opts = market(seed, budget, seed%2 == 0)
            opts = {k:v[:4] for k,v in opts.items()}
            native = gear_core.build(player, book, opts, budget)
            self.assertIsNotNone(native)
            spans = []
            size = prod(map(len,opts.values()))
            stride = size
            for slot,items in opts.items():
                stride //= len(items)
                spans.append((slot,items,stride))
            expected = []
            for group in product(*opts.values()):
                row = list(player.original)
                for slot,v in zip(opts,group,strict=True):
                    row[slot] = v
                row = tuple(row)
                expected.append(row if player.valid(row) and player.receipt(row,book,budget) is not None else None)
            seen = set(x for x in expected[::13] if x)
            cursor = 0
            while cursor<size:
                end, rows, bad, expensive = native.full(cursor, spans, seen, 12)
                self.assertLessEqual(end,size)
                self.assertEqual(rows,[x for x in expected[cursor:end] if x and x not in seen])
                self.assertEqual(bad+expensive, expected[cursor:end].count(None))
                cursor = end
            self.assertEqual(cursor, size)

    def test_huge_prefix_is_counted_without_float_rounding(self):
        player,book,opts = market(7, 100)
        bad = opts[14][1]
        big = {14:[bad], **{slot:[gear_core.EMPTY]*137 for slot in range(12)}}
        player.owned.clear()
        book.drops.clear()
        native = gear_core.build(player,book,big,0)
        size = 137**12
        spans = [(slot,items,137**(12-i)) for i,(slot,items) in enumerate(big.items())]
        self.assertEqual(native.full(0,spans,set(),12),(size,[],0,size))
