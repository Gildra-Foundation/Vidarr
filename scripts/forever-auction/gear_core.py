"""In-process Rust selection over a job-local, immutable market index."""
from array import array
from collections import Counter
from contextlib import contextmanager
import ctypes
import json
from functools import lru_cache
import os
from pathlib import Path
import sys
from struct import Struct

from auctions import Buyouts, Lot
from variants import Variant
from player_gear import EMPTY, RULES, SLOTS, Worn

N = len(SLOTS)
DEFAULT = Path(__file__).with_name("libgear.so")


@lru_cache(maxsize=2)
def _load(path):
    lib = ctypes.CDLL(path)
    if lib.gear_version() != 3:
        raise RuntimeError("Unexpected gear kernel ABI")
    lib.gear_run.argtypes = [ctypes.c_uint32] + [ctypes.c_void_p, ctypes.c_size_t] * 3
    lib.gear_run.restype = ctypes.c_ssize_t
    lib.gear_exchange.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t,
                                  ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    lib.gear_exchange.restype = ctypes.c_void_p
    lib.gear_reply_free.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    lib.gear_reply_free.restype = None
    return lib


def library():
    path = os.environ.get("GILDRA_GEAR_LIBRARY")
    if path is None:
        path = str(DEFAULT) if DEFAULT.is_file() else ""
    if not path and os.environ.get("GILDRA_GEAR_REQUIRED") == "1":
        raise RuntimeError("The Forever market service requires the Rust gear kernel")
    return _load(path) if path else None


def require_library():
    """The service, standby process and job child must never select the test interpreter."""
    os.environ["GILDRA_GEAR_REQUIRED"] = "1"
    return library()


def exchange(op, config, data):
    def pack(value):
        return value if isinstance(value, bytes) else json.dumps(
            value, separators=(",", ":"), allow_nan=False).encode()
    lib = library()
    left, right = pack(config), pack(data)
    length = ctypes.c_size_t()
    ptr = lib.gear_exchange(op, left, len(left), right, len(right), ctypes.byref(length))
    if not ptr:
        raise RuntimeError("Failed gear operation")
    try:
        raw = ctypes.string_at(ptr, length.value)
    finally:
        lib.gear_reply_free(ptr, length)
    if op == 1 and raw.startswith(b"LOT1"):
        return raw
    answer = json.loads(raw)
    if isinstance(answer, dict) and "error" in answer:
        raise ValueError(answer["error"])
    return answer


_LENGTH = Struct("<I")
_GROUP = Struct("<9Q")
_LOT = Struct("<3Q")


class LotSpan:
    """Immutable view of a variant's physical buyouts in the native reply."""
    __slots__ = ("data", "offset", "count")

    def __init__(self, data, offset, count):
        self.data, self.offset, self.count = data, offset, count

    def __len__(self):
        return self.count

    def __iter__(self):
        for i in range(self.count):
            yield Lot(*_LOT.unpack_from(self.data, self.offset + i*_LOT.size))


def _database(catalog):
    return dict(items=catalog.items, suffixes=catalog.suffixes, enchants=catalog.enchants)


@contextmanager
def pin_catalog(catalog):
    """Prepare a reviewed immutable combat database before taking a job."""
    if not library():
        yield
        return
    if hasattr(catalog, "gear_handle"):
        raise RuntimeError("Catalog is already pinned")
    handle = exchange(7, None, _database(catalog))
    try:
        catalog.gear_handle = handle
        catalog.gear_index = json.dumps(_index(catalog), separators=(",", ":")).encode()
        yield
    finally:
        vars(catalog).pop("gear_index", None)
        vars(catalog).pop("gear_handle", None)
        exchange(8, handle, None)


def _index(catalog):
    return dict(items={k: [list(v.get("scalingOptions", {})), v.get("randomSuffixOptions", [])]
                         for k, v in catalog.items.items()}, suffixes=list(catalog.suffixes))


def buyouts(snapshot, catalog, enhanced=False):
    if enhanced:
        from improvements import Improvements, PERMANENT
        config = dict(_index(catalog), enhancements=dict(products=PERMANENT, enchants=catalog.enchants))
    else:
        config = getattr(catalog, "gear_index", None) or _index(catalog)
    raw = exchange(1, config, snapshot)
    cursor = 8 + _LENGTH.unpack_from(raw, 4)[0]
    book = Buyouts([])
    header = json.loads(raw[8:cursor])
    if enhanced:
        header, products = header
        book.improvements = Improvements.from_index(products, catalog)
    book.counts.update(header)
    book.indexed = {}
    book.packed = raw
    while cursor < len(raw):
        base, suffix, price, single, low, high, first, second, n = _GROUP.unpack_from(raw, cursor)
        cursor += _GROUP.size
        v = Variant(base, suffix)
        lots = LotSpan(raw, cursor, n)
        cursor += n * _LOT.size
        if not n or cursor > len(raw):
            raise RuntimeError("Invalid native auction index")
        ids = (first, second) if second else (first,)
        book.by_item[v] = lots
        book.indexed[v] = lots, (price, (single,)), ((high << 64) | low, ids) if first else None
    return book


class UnsupportedMarket(Exception):
    """The original interpreter handles markets outside the compact format."""


def build(player, book, options, budget):
    lib = library()
    if not lib or not options or budget >= 2**53-1:
        return None
    try:
        return Market(lib, player, book, options, budget)
    except UnsupportedMarket:
        return None


class Market:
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
                    raise UnsupportedMarket()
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
            raise UnsupportedMarket()

    def _quotes(self, book, budget):
        # Cap prices at the first unaffordable copper before conversion to double.
        # The final receipt still selects actual auction IDs with the original tie-break.
        variants = dict.fromkeys(w.variant for w in self.items)
        if type(book) is not Buyouts or getattr(book.quote, "__wrapped__", None) != book._quote:
            raise UnsupportedMarket()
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
            raise UnsupportedMarket()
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


@contextmanager
def prepare(player, book, slots, budget, allowed=None):
    """Pin one native search table until this worker turn ends, even on cancellation."""
    def worn(x):
        return x.base, x.suffix, x.enchant

    def key(x):
        return x.base, x.suffix

    packed = getattr(book, "packed", b"")
    extras = [] if packed else [(key(v), [(l.id, l.copper, l.quantity) for l in lots])
                                 for v, lots in book.by_item.items()]
    improvements = getattr(book, "improvements", None)
    config = dict(budget=budget, character=_character(player),
                  original=list(map(worn, player.original)), owned=[(worn(w),n) for w,n in player.owned.items()],
                  db=getattr(player.catalog, "gear_handle", None) or _database(player.catalog),
                  drops=list(map(key, book.drops)), slots=list(slots), lots=extras,
                  effects=improvements.effects if improvements else {}, prices=improvements.prices if improvements else {},
                  allowed=None if allowed is None else {s:list(map(key, allowed[s])) for s in slots})
    handle, items, domains, fields, size, own_size = exchange(2, config, packed)
    try:
        job = Prepared(handle, player, items, domains, fields, size, own_size)
        del config, items, domains, extras
        yield job
    finally:
        exchange(3, handle, None)


class Prepared(Market):
    window_op = 6

    def __init__(self, handle, player, items, domains, fields, size, own_size):
        self.lib = library()
        self.player = player
        self.handle = handle
        self.items = [Worn(*v) for v in items]
        self.ids = {item:i for i,item in enumerate(self.items)}
        self.options = {int(slot):[self.items[i] for i in rows] for slot,rows in domains.items()}
        self.fields = fields
        self.size = int(size)
        self.own_size = int(own_size)
        self.own = object()
        self._seen = None

    def resume(self, cursor, seen, limit, own=False):
        keys = self._ids(seen) if seen is not None and seen is not self._seen else None
        end,rows,invalid,expensive = exchange(19,self.handle,(str(cursor),limit,own,keys))
        if keys is not None:
            self._seen = seen
        return int(end),list(map(self._gear,rows)),int(invalid),int(expensive)

    def small(self, domain):
        own = domain is not self.options
        end = self.own_size if own else self.size
        rows = []
        cursor = 0
        while cursor<end:
            cursor,window,_,_ = self.resume(cursor,None,256,own)
            rows.extend(window)
        return rows

    def merge(self, purchases, upgrades):
        rows = exchange(20,self.handle,(self._ids(purchases),self._ids(upgrades)))
        return list(map(self._gear,rows))

    def ranges(self, weights):
        return tuple((i, int(a) if a.is_integer() else a, int(b) if b.is_integer() else b)
                     for i,a,b in exchange(5, self.handle, weights))

    def fit(self, model, curves, weights, errors, hands, limit, ratings):
        config = dict(axes=model.axes, means=model.means, curves=[c.record() for c in curves],
                      weights=weights, errors=errors, hands=hands, limit=limit, ratings=ratings,
                      compensated=sys.version_info >= (3,12))
        fitted, labels = exchange(12,self.handle,config)
        return {int(i):x for i,x in fitted.items()}, [(used,tuple(knots)) for used,knots in labels]

    def quick(self, options, weights, weapon_weights, limit, model):
        if model:
            result = exchange(13,self.handle,options is not self.options)
        else:
            args, indices = self._model(weights, weapon_weights, limit, None)
            result = exchange(4, self.handle, dict(args=args.tolist(), indices=indices, weights=weights,
                                               own=options is not self.options))
        return [self._gear(result[i:i+N]) for i in range(0, len(result), N)]

    def _ids(self, gears):
        return [list(map(self.ids.__getitem__, g)) for g in gears]

    def canonical(self, gears):
        rows = exchange(17,self.handle,self._ids(gears))
        return list(map(self._gear,rows))

    def preview(self, options, refine):
        pool,probes = exchange(15,self.handle,(options is not self.options,refine))
        return list(map(self._gear,pool)),list(map(self._gear,probes))

    def refine(self, pool, probes, baseline, scores):
        data = dict(pool=self._ids(pool),probes=self._ids(probes),baseline=baseline[:32],scores=scores)
        return list(map(self._gear,exchange(16,self.handle,data)))

    def screen(self, options, pool, baseline, reserve=True):
        candidates = self._ids(pool)
        rows,cut = exchange(14,self.handle,(options is not self.options,reserve,baseline,candidates))
        return [self._gear(row) for row in rows],cut

    def receipts(self, gears):
        rows = self._ids(gears)
        return [Invoice(*row) for row in exchange(6, self.handle, rows)]


class Invoice:
    """Format the kernel's already allocated shopping list for the website."""
    __slots__ = ("valid", "price", "ids", "lines", "sources", "equipment_ids")

    def __init__(self, valid, data):
        self.valid = valid
        if data is None:
            self.price, self.ids, self.lines, self.sources, self.equipment_ids = None, (), (), (), ()
        else:
            self.price, ids, self.lines, self.sources, self.equipment_ids = data
            self.ids = tuple(ids)

    def __iter__(self):
        return iter((self.price, self.ids))

    def changes(self, player, gear, book):
        def name(x):
            return player.catalog.name(x.variant) if x.base else None
        rows = []
        for s, source in self.sources:
            w, old = gear[s], player.original[s]
            row = dict(slot=SLOTS[s], item=w.proto(), name=name(w), oldItem=old.proto(),
                       oldName=name(old), acquisition=source)
            if source == "loot":
                row["sources"] = book.drops[w.variant]
            rows.append(row)
        return rows

    def enhancements(self):
        from improvements import PERMANENT
        return [dict(id=ident, name=PERMANENT[product][2], quantity=n, copper=copper, enhancement=True)
                for ident, product, n, copper in self.lines]


def _numbers(op, values, args, size):
    data = values if isinstance(values, array) and values.typecode == "d" else array("d", values)
    config = array("d", args)
    out = array("d", [0.]) * size
    if not data:
        raise ValueError("Empty fight sample")
    n = library().gear_run(op, *data.buffer_info(), *config.buffer_info(), *out.buffer_info())
    if not 0 <= n <= size:
        raise ValueError("Invalid combat sample")
    return out[:n]


def moments(values):
    return tuple(_numbers(7, values, [1], 2))


def mean(values):
    return _numbers(7, values, [0], 1)[0]


def _round(phase, rows, samples, budget, domain_size, base=()):
    if not rows:
        return rows
    n = len(samples[0])
    if len(samples) != len(rows) or any(len(v)!=n for v in samples):
        raise ValueError("Incomplete simulation round")
    values = array("d", base)
    for row in samples:
        values.extend(row)
    args = [phase,n,budget,min(domain_size,73),*(price for _,(price,_) in rows)]
    return [rows[int(i)] for i in _numbers(7,values,args,len(rows))]


def screen(rows, samples, baseline, budget, domain_size):
    return _round(2, rows, samples, budget, domain_size, baseline[:len(samples[0])])


def finalists(rows, scores, budget, domain_size, order):
    return _round(3 if order else 4, rows, [scores[g][:100] for g,_ in rows], budget, domain_size)


def decide(baseline, samples, base_dps, cost, gear, current, efficient):
    if len(baseline)!=len(samples):
        raise ValueError("Incomplete paired combat")
    args = [5,base_dps,cost,*gear,current[0],current[1],*current[2]]
    if efficient:
        args.extend((*efficient[:3],*efficient[3]))
    values = array("d",baseline)
    values.extend(samples)
    reply = _numbers(7,values,args,6)
    if reply:
        wins,saves,dps,gain,value,error = reply
        return bool(wins),bool(saves),dps,gain,value if cost else None,error


def _coefficients(rows):
    return ({i:x for i,x,_ in rows}, {i:e for i,_,e in rows})


def read_weights(rows, fields, steps, weapon=False):
    data = exchange(9, dict(fields=fields, steps=steps, seeds=[], n=0, weapon=weapon), rows)
    return _coefficients(data)


def slopes(scores, fields, steps, seeds, n, weapon):
    coefficients, rows = exchange(9, dict(fields=fields, steps=steps, seeds=seeds, n=n, weapon=weapon),
                                  scores.tobytes())
    weights, errors = _coefficients(coefficients)
    return weights, rows, errors



def designs(spans,weights,ratings,max_axes):
    corners,curves = exchange(11,(ratings,max_axes,weights),spans)
    return tuple(spans[i] for i in corners),tuple(spans[i] for i in curves)

def _character(player):
    return dict(rules=player.rules, faction=player.faction, dual=player.dual_wield,
                professions=list(player.professions), enchanting=RULES["professions"]["Enchanting"])


def admit(player, rows, equipped=False):
    catalog = player.catalog
    db = getattr(catalog, "gear_handle", None)
    if db is None:
        # HTTP validation and standalone imports need only the records in this document.
        ids = {w[0] for w in rows}
        effects = {w[2] for w in rows if type(w[2]) is int}
        suffixes = {w[1][0] for w in rows if isinstance(w[1],list) and len(w[1])==1 and type(w[1][0]) is int}
        db = dict(items={i:catalog.items[i] for i in ids if i in catalog.items},
                  enchants={i:catalog.enchants[i] for i in effects if i in catalog.enchants},
                  suffixes={i:catalog.suffixes[i] for i in suffixes if i in catalog.suffixes})
    valid, accepted, slot = exchange(18,_character(player),dict(equipped=equipped,rows=rows,db=db))
    if equipped:
        if slot is not None:
            base,_,enchant = accepted[0]
            raise ValueError(f"Invalid enchant {enchant} on {catalog.items[base]['name']} in {SLOTS[slot]}")
        for i,(before,after) in enumerate(zip(rows,accepted,strict=True)):
            if before[0] and not after:
                raise ValueError(f"Invalid equipped item {before[0]} in {SLOTS[i]}")
        if not valid:
            raise ValueError("Baseline violates weapon or unique-equipped restrictions")
    return [Worn(*v) for v in accepted if v]


def set_effects(baseline,winner,before,after):
    values = array("d",baseline)
    for row in (winner,before,after):
        values.extend(row)
    return _numbers(7,values,[6],3)


def scenario(values,base):
    return _numbers(7,values,[7,base],2)
