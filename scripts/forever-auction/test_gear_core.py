"""Differential checks against the independent Python search, including exact order."""
from random import Random
import unittest

import gear_core
import sys
from array import array
from collections import Counter
from auctions import Buyouts
from gear_core import N
from player_gear import EMPTY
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
        engine = ReferenceTables(gear_core.library(), player, book, opts, 100)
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
            engine = ReferenceTables(gear_core.library(), player, book, opts, budget)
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
            native = ReferenceTables(gear_core.library(), player, book, opts, budget)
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
        big = {14:[bad], **{slot:[EMPTY]*137 for slot in range(12)}}
        player.owned.clear()
        book.drops.clear()
        native = ReferenceTables(gear_core.library(), player,book,big,0)
        size = 137**12
        spans = [(slot,items,137**(12-i)) for i,(slot,items) in enumerate(big.items())]
        self.assertEqual(native.full(0,spans,set(),12),(size,[],0,size))


# Independent adapter for the original compact table ABI. It never ships as a service dependency.
class ReferenceTables:
    window_op = 4

    def __init__(self, lib, player, book, options, budget):
        self.lib = lib
        self.player = player
        self.options = options
        self.items = sorted({EMPTY, *player.original, *(v for values in options.values() for v in values)})
        self.ids = {item: i for i, item in enumerate(self.items)}
        self.stats = None
        counts = Counter()
        for w, count in player.owned.items():
            counts[w.variant] += count
        variants = self._quotes(book, budget)
        products = {}
        classes = {}
        prices = array("d")
        rows = array("d")
        improvements = getattr(book, "improvements", None)

        def product_group(w):
            if not improvements or not w.enchant:
                return 0
            keys = tuple(sorted(improvements.choices(player, w).get(w.enchant, ())))
            if not keys:
                return 0
            if keys not in classes:
                if any(k in products for k in keys):
                    # Overlapping, nonidentical sets require shared inventory allocation.
                    raise AssertionError("Invalid reference fixture")
                classes[keys] = len(classes)+1
                products.update(dict.fromkeys(keys, classes[keys]))
                units = []
                for price, _, quantity in sorted(o for k in keys for o in improvements.prices[k]):
                    units.extend([min(price, budget+1)] * min(quantity, N-len(units)))
                    if len(units) == N:
                        break
                prices.extend(units + [-1]*(N-len(units)))
            return classes[keys]

        for w in self.items:
            v = w.variant
            variant, one, two = variants[v]
            record = player.catalog.items.get(w.base, {})
            info = record.get("scalingOptions", {}).get("0", {})
            effect = any(record.get(k) for k in ("itemEffects", "setId", "procRate"))
            rows.extend((w.base, bool(record.get("unique")), record.get("limitCategory") or 0,
                         record.get("handType") == 4, player.owned[w], variant, counts[v],
                         one, two, bool(w.enchant), product_group(w),
                         info.get("ilvl", 0) if effect else -1, info.get("unroundedDps", 0)))
        self.table = array("d", [budget, len(self.items), len(classes)])
        self.table.extend(self.ids[w] for w in player.original)
        self.table.extend(rows)
        self.table.extend(prices)
        self.data = self._domains(options)
        if len(self.data) > 16_777_216:
            raise AssertionError("Invalid reference fixture")

    def _quotes(self, book, budget):
        # Cap prices at the first unaffordable copper before conversion to double.
        # The final receipt still selects actual auction IDs with the original tie-break.
        variants = dict.fromkeys(w.variant for w in self.items)
        if type(book) is not Buyouts or getattr(book.quote, "__wrapped__", None) != book._quote:
            raise AssertionError("Invalid reference fixture")
        if book.indexed is not None:
            # One index covers budget screening, traversal and exact physical receipts.
            def amount(v, n):
                quote = book.quote(v, n)
                return min(quote[0], budget+1) if quote else -1
            return {v: (i, amount(v, 1), amount(v, 2)) for i, v in enumerate(variants)}
        offers = array("d")
        for variant in variants:
            if variant in book.drops:
                offers.append(-1)
                continue
            lots = book.by_item.get(variant, ())
            offers.append(len(lots))
            for lot in lots:
                offers.append(min(lot.copper, budget+1))
                offers.append(min(lot.quantity, 2))
        if len(offers) > 16_777_216:
            raise AssertionError("Invalid reference fixture")
        quotes = self._call(5, offers, array("d", [budget]), 2*len(variants))
        if len(quotes) != 2*len(variants):
            raise RuntimeError("Incomplete market prices")
        for i, variant in enumerate(variants):
            variants[variant] = i, quotes[2*i], quotes[2*i+1]
        return variants

    def _domains(self, options):
        data = self.table[:]
        data.append(len(options))
        for slot, values in options.items():
            data.extend((slot, len(values)))
            data.extend(self.ids[v] for v in values)
        return data

    def _call(self, op, data, args, size):
        out = array("d", [0.]) * size
        n = self.lib.gear_run(op, *data.buffer_info(), *args.buffer_info(), *out.buffer_info())
        if not 0 <= n <= size:
            raise RuntimeError("Invalid gear kernel response")
        return out[:n]

    def _gear(self, values):
        return tuple(self.items[int(i)] for i in values)

    @staticmethod
    def _model(weights, weapon_weights, limit, model):
        indices = model.indices if model else ()
        args = array("d", (limit, sys.version_info >= (3, 12), len(indices),
                           len(model.axes) if model else 0, len(model.curves) if model else 0))
        args.extend(weapon_weights.get(i, 0) for i in range(14, 17))
        if model:
            args.extend(weights[i] for i in indices)
            for _, lo, hi in model.axes:
                args.extend((lo, hi))
            args.extend(model.means)
            args.append(model.interpolate({}))
            for curve in model.curves:
                args.extend((indices.index(curve.stat), model._local_slopes.get(curve.stat, 0), len(curve.knots)))
                for knot in curve.knots:
                    args.extend(knot)
        else:
            args.extend((0, 0))
        return args, indices

    def quick(self, options, weights, weapon_weights, limit, model):
        args, indices = self._model(weights, weapon_weights, limit, model)
        if self.stats is None:
            self.stats = [self.player.ranking_stats(w) for w in self.items]
        for stats in self.stats:
            args.append(sum(weights.get(i, 0)*v for i, v in stats.items()))
            if indices:
                args.extend(stats.get(i, 0) for i in indices)
        data = self.data if options is self.options else self._domains(options)
        result = self._call(3, data, args, limit*N)
        if not result or len(result) % N:
            raise RuntimeError("Invalid preview length")
        return [self._gear(result[i:i+N]) for i in range(0, len(result), N)]

    def small(self, domain):
        # The entire direct-search domain is bounded by the preview limit.
        data = self.data if domain is self.options else self._domains(domain)
        args = array("d", [256]+[0]*len(domain))
        start = 1+2*len(domain)
        result = self._call(self.window_op, data, args, start+256*N)
        return [self._gear(result[i:i+N]) for i in range(start,len(result),N)]

    def full(self, cursor, spans, seen, limit):
        args = array("d", [limit])
        args.extend((cursor // stride) % len(items) for _, items, stride in spans)
        if not hasattr(self, "_preview") or self._preview is not seen:
            self._preview = seen
            self._seen_ids = array("d", (self.ids[x] for g in seen for x in g))
        args.extend(self._seen_ids)
        start = 1+2*len(spans)
        data = self._call(self.window_op, self.data, args, start+limit*N)
        if len(data)<start or (len(data)-start)%N:
            raise RuntimeError("Invalid exhaustive search window")
        invalid = sum(int(data[1+2*i])*stride for i, (_, _, stride) in enumerate(spans))
        expensive = sum(int(data[2+2*i])*stride for i, (_, _, stride) in enumerate(spans))
        window = [self._gear(data[i:i+N]) for i in range(start,len(data),N)]
        consumed = invalid+expensive+int(data[0])+len(window)
        if not consumed:
            raise RuntimeError("Search cursor did not advance")
        return cursor+consumed, window, invalid, expensive
