"""In-process Rust selection over a job-local, immutable market index."""
from array import array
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
from player_gear import RULES, SLOTS, Worn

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


class Prepared:
    """Conversion between character slots and opaque IDs allocated by the Rust job."""

    def _gear(self, values):
        return tuple(self.items[i] for i in values)

    def __init__(self, handle, player, items, domains, fields, size, own_size):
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
            args = [limit, int(sys.version_info >= (3,12)), 0, 0, 0,
                    *(weapon_weights.get(i,0) for i in range(14,17)), 0, 0]
            result = exchange(4, self.handle, dict(args=args, indices=[], weights=weights,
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
