"""M82. Exact additive seeds for the verified static gems and ring enchants."""

import argparse
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import chain, combinations_with_replacement
import json
from math import isfinite
from pathlib import Path
from struct import Struct
import subprocess
from time import perf_counter

from .fury90_gems import BUDGET, HOSTS, pool, quote
from .fury_report import write


@dataclass(frozen=True, eq=False)
class Group:
    offers: tuple
    prices: tuple
    vectors: tuple
    width: int

    def decode(self, code, available):
        picks = []
        mask = (1 << self.width) - 1
        if code < 0:
            raise ValueError("invalid receipt code")
        while code:
            index = code & mask
            if not 1 <= index <= len(self.offers):
                raise ValueError("invalid receipt index")
            picks.append(self.offers[index - 1])
            code >>= self.width
        if len(picks) > len(available):
            raise ValueError("too few retained hosts")
        return [replace(v, slot=s) for v, s in zip(reversed(picks), available)]


def build(offers, capacity, width):
    """Canonical multisets include all sizes, including the empty purchase."""
    if len(offers) >= (1 << width) or len({o.item for o in offers}) != len(offers):
        raise ValueError("ambiguous commodity or receipt index")
    vectors = {}
    prices = []
    for n in range(capacity + 1):
        for indices in combinations_with_replacement(range(len(offers)), n):
            price = strength = crit = haste = mastery = vers = code = qty = 0
            prev = -1
            for index in indices:
                v = offers[index]
                if index == prev:
                    price -= v.units[qty - 1]
                else:
                    qty = 0
                prev = index
                amount = v.units[qty]
                if amount is None or (v.category and strength):
                    break
                qty += 1
                price += amount
                if price > BUDGET:
                    break
                code = (code << width) + index + 1
                strength += v.strength
                crit += v.ratings[0]
                haste += v.ratings[1]
                mastery += v.ratings[2]
                vers += v.ratings[3]
            else:
                prices.append(price)
                key = (strength, crit, haste, mastery, vers)
                if key not in vectors or (price, code) < vectors[key]:
                    vectors[key] = (price, code)
    ordered = sorted((price, *key, code) for key, (price, code) in vectors.items())
    return Group(offers, tuple(sorted(prices)), tuple(ordered), width)


@lru_cache(maxsize=32)
def group(root, snapshot, kind, capacity):
    slots = HOSTS if kind == "gem" else HOSTS[1:]
    goods = [o for o in pool(root, snapshot).values() if o.kind == kind]
    unique = tuple(
        sorted((v for v in goods if v.slot == slots[0]), key=lambda v: v.item)
    )
    if (
        set(goods) != {replace(v, slot=s) for s in slots for v in unique}
        or any(v.category != (698 if v.strength else 0) for v in unique)
        or (kind == "enchant" and any(v.category for v in unique))
    ):
        raise ValueError("host-specific or conditional choices")
    return build(unique, capacity, 7 if kind == "gem" else 5)


def groups(root, snapshot, changes):
    sockets = tuple(s for s in HOSTS if s not in changes)
    rings = tuple(s for s in HOSTS[1:] if s not in changes)
    gems = group(root, snapshot, "gem", len(sockets))
    scrolls = group(root, snapshot, "enchant", len(rings))
    if {o.item for o in gems.offers} & {o.item for o in scrolls.offers}:
        raise ValueError("shared stock between groups")
    return sockets, rings, gems, scrolls


@lru_cache(maxsize=256)
def frontier(group, weights, is_gem):
    """Best additive scores at increasing prices for one fixed weight request."""
    a, b, c, d, e = [[k * i for i in range(129)] for k in weights]
    points = []
    high = -1
    for price, x, y, z, t, u, receipt in group.vectors:
        value = a[x] + b[y] + c[z] + d[t] + e[u]
        if value > high:
            high = value
            points.append((price, value, receipt))
        elif (
            is_gem
            and value == high
            and price == points[-1][0]
            and receipt < points[-1][2]
        ):
            points[-1] = (price, value, receipt)
    return points


def winner(gems, scrolls, weights, budget):
    """One budget sweep. Exact binary-float weights avoid unstable tie breaks."""
    if len(weights) != 5 or not all(isfinite(x) for x in weights):
        raise ValueError("expected five finite stat weights")
    ratios = [float(x).as_integer_ratio() for x in weights]
    denom = max(d for _, d in ratios)
    scaled = tuple(n * (denom // q) for n, q in ratios)
    options = frontier(scrolls, scaled, False)
    best = (0, 0, 0, 0)
    top = cost = code = index = 0
    for price, value, receipt in reversed(frontier(gems, scaled, True)):
        if price > budget:
            continue
        while index < len(options) and options[index][0] <= budget - price:
            cost, top, code = options[index]
            index += 1
        candidate = (top + value, -price - cost, -receipt, -code)
        if candidate > best:
            best = candidate
    return -best[2], -best[3]


def best(root, snapshot, weights, changes=(), spent=0):
    """Maximize (strength, crit, haste, mastery, versatility) weights within budget."""
    blocked = set(changes)
    quote((), blocked, spent)
    sockets, rings, gems, scrolls = groups(root, snapshot, blocked)
    g, e = winner(gems, scrolls, weights, BUDGET - spent)
    return quote(gems.decode(g, sockets) + scrolls.decode(e, rings), blocked, spent)


def compile_join(folder):
    exe = folder / "fury90_bundles"
    subprocess.run(
        ["rustc", "--edition=2021", "-O", Path(__file__).with_suffix(".rs"), "-o", exe],
        check=True,
    )
    return exe


def join(exe, output, gems, enchants, budget):
    def affordable(group):
        return [v for v in group.vectors if v[0] <= budget]

    left, right = affordable(gems), affordable(enchants)
    raw = bytearray(Struct("<3I").pack(budget, len(left), len(right)))
    pack = Struct("<7I").pack
    for row in chain(left, right):
        raw.extend(pack(*row))
    with output.open("wb") as stream:
        subprocess.run([exe], input=raw, stdout=stream, check=True, timeout=90)
    return output.stat().st_size // 8


def receipts(root, snapshot, path, changes=(), spent=0):
    """Decode and reprice a file written for these same retained hosts."""
    blocked = set(changes)
    sockets, rings, gems, enchants = groups(root, snapshot, blocked)
    with path.open("rb") as stream:
        while chunk := stream.read(65536):
            for code, cost in Struct("<2I").iter_unpack(chunk):
                selected = gems.decode(code >> 10, sockets) + enchants.decode(
                    code & 1023, rings
                )
                result = quote(selected, blocked, spent)
                if result.cost != cost:
                    raise ValueError("stale bundle cost")
                yield result


def run(root, output):
    folder = root / "m82/gems"
    exe = compile_join(folder)
    start = perf_counter()

    def one(region):
        before = perf_counter()
        snapshot = region["snapshot"]
        _, _, gems, enchants = groups(root, snapshot, ())
        count = sum(bisect_right(enchants.prices, BUDGET - g) for g in gems.prices)
        path = folder / (snapshot + ".bundles")
        n = join(exe, path, gems, enchants, BUDGET)
        return dict(
            snapshot=snapshot,
            gem_multisets=len(gems.prices),
            enchant_multisets=len(enchants.prices),
            joint_multisets=count,
            distinct_static_vectors=n,
            bytes=8 * n,
            elapsed_s=round(perf_counter() - before, 5),
        )

    regions = json.loads((folder / "verified.json").read_bytes())["regions"]
    with ThreadPoolExecutor(max_workers=2) as workers:
        rows = list(workers.map(one, regions))
    elapsed = round(perf_counter() - start, 5)
    for row in rows:
        row["batch_wall_s"] = elapsed
        print(row)
    write(output, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda s: Path(s).resolve())
    parser.add_argument("output", type=Path)
    run(**vars(parser.parse_args()))
