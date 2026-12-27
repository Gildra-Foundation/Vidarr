"""Audit the entire affordable two-slot universe before using any combat scores."""

import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import subprocess
from time import perf_counter

OFFERS = "485b932eb642a5e96a858d9f2f28662b8a11b46094fe9ac73eee9e554ab6f4fd"
from .fury90_import import SLOTS
from .fury90_inputs import BUDGET, inventory, quote
from .fury_report import write


def rule(equip):
    category = equip.get("limitCategoryId") or 0
    return (
        equip["itemId"],
        int(equip["uniqueEquipped"]),
        category,
        equip["limitQuantity"] if category else 0,
    )


def pack(base, offers):
    equipped = {r["slotType"]: r for r in base}
    if not quote(base, ()) or len(base) != len(equipped):
        raise ValueError("invalid retained equipment")
    groups = {slot: [] for slot in equipped}
    lots = {}
    ladders = {}
    seen = set()
    for offer in offers:
        key = (offer.slot, offer.key)
        if key in seen or not offer.lots or tuple(sorted(offer.lots)) != offer.lots:
            raise ValueError("duplicate or unordered variant")
        seen.add(key)
        if ladders.setdefault(offer.key, offer.lots) != offer.lots:
            raise ValueError("inconsistent stock across slots")
        if len(set(a for _, a in offer.lots)) != len(offer.lots):
            raise ValueError("stock reused")
        for price, auction in offer.lots:
            if (
                min(price, auction) <= 0
                or lots.setdefault(auction, offer.key) != offer.key
            ):
                raise ValueError("conflicting physical lot")
        groups[offer.slot].append(offer)
    payload = [BUDGET, len(base)]
    for item in base:
        payload.extend(rule(item))
    for group in groups.values():
        group.sort(key=lambda p: p.key)
        payload.append(len(group))
        for p in group:
            price, auction = p.lots[0]
            second = p.lots[1][0] if len(p.lots) > 1 else 0
            payload.extend(
                (
                    *rule(p.equip),
                    auction,
                    price,
                    second,
                    p.level,
                    int(p.item is not None),
                )
            )
    return groups, payload


def stream(exe, payload, *flags):
    result = subprocess.run(
        [exe, *flags],
        input=" ".join(map(str, payload)),
        text=True,
        check=True,
        stdout=subprocess.PIPE,
        timeout=60,
    )
    return iter(result.stdout.splitlines())


def coverage(base, groups, x, y, line):
    a, b, conflict, stock, budget, direct, native, repeat, i, j, cost = map(
        int, line.split()
    )
    left, right = base[x]["slotType"], base[y]["slotType"]
    total = len(groups[left]) * len(groups[right])
    if (
        (a, b) != (x, y)
        or min(conflict, stock, budget, direct, native, repeat) < 0
        or conflict + stock + budget + direct + native != total
        or repeat > direct + native
    ):
        raise ValueError("unbalanced pair coverage")
    best = ()
    if direct + native:
        if min(i, j, cost) <= 0:
            raise ValueError("missing pair")
        best = (groups[left][i - 1], groups[right][j - 1])
        receipt = quote(base, best)
        if not receipt or receipt[0] != cost:
            raise ValueError("inconsistent receipt")
    elif i or j or cost:
        raise ValueError("unexpected winner")
    return (
        dict(
            left=left,
            right=right,
            total=total,
            conflict=conflict,
            stock=stock,
            over_budget=budget,
            affordable=direct + native,
            direct=direct,
            native=native,
            repeated=repeat,
            highest_level_sum=sum(p.level for p in best),
            lowest_cost_at_highest=cost,
        ),
        best,
    )


def pairs(exe, base, offers):
    groups, payload = pack(base, offers)
    for (x, y), line in zip(
        combinations(range(len(groups)), 2), stream(exe, payload), strict=True
    ):
        yield coverage(base, groups, x, y, line)


def seeds(root):
    raw = (root / "picker/offers.jsonl").read_bytes()
    if sha256(raw).hexdigest() != OFFERS:
        raise ValueError("unexpected control market")
    for row in map(json.loads, raw.splitlines()):
        if len(row["parts"]) == 2 and not row["enhancements"]:
            yield row


def comparisons(root, exe):
    known = defaultdict(list)
    for row in seeds(root):
        known[row["snapshot"], row["realm"]].append(row)
    for scope, base, offers in inventory(root):
        per_slot = {v["slotType"]: v for v in base}
        if len(base) != len(SLOTS) or per_slot.keys() != SLOTS.keys():
            raise ValueError("unexpected base slots")
        base = [per_slot[s] for s in SLOTS]
        by_key = {(p.slot, p.key): p for p in offers}
        selected = {}
        for row in known.pop(scope):
            picks = tuple(by_key[slot, key] for slot, key, *_ in row["parts"])
            cost, parts = quote(base, picks)
            if row["cost"] != cost or tuple(map(tuple, row["parts"])) != parts:
                raise ValueError("stale seed")
            key = tuple(p.slot for p in picks)
            if key in selected:
                raise ValueError("duplicate slot seed")
            selected[key] = (sum(p.level for p in picks), cost, picks)
        for coverage, best in pairs(exe, base, offers):
            key = coverage["left"], coverage["right"]
            level, cost, picks = selected.pop(key, (0, 0, ()))
            if level > coverage["highest_level_sum"] or (
                level
                and level == coverage["highest_level_sum"]
                and cost < coverage["lowest_cost_at_highest"]
            ):
                raise ValueError("inconsistent level maximum")
            yield dict(
                snapshot=scope[0],
                realm=scope[1],
                **coverage,
                tested=int(cost > 0),
                seed_level_sum=level,
                seed_cost=cost
            ), base, picks, best
        if selected:
            raise ValueError("missing comparison")
    if known:
        raise ValueError("unexpected markets")


def run(root, exe, output):
    start = perf_counter()
    rows = [row for row, *_ in comparisons(root, exe)]
    if len(rows) != 12 * 120:
        raise ValueError("incomplete markets")
    write(output, rows)
    print("seconds", perf_counter() - start)
    for k in (
        "total",
        "affordable",
        "conflict",
        "stock",
        "over_budget",
        "direct",
        "native",
        "repeated",
        "tested",
    ):
        print(k, sum(r[k] for r in rows))
    print(
        "higher level sum",
        sum(r["highest_level_sum"] > r["seed_level_sum"] for r in rows),
    )
    print(
        "same levels cheaper",
        sum(
            r["highest_level_sum"] == r["seed_level_sum"]
            and r["lowest_cost_at_highest"] < r["seed_cost"]
            for r in rows
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "exe", "output"):
        p.add_argument(name, type=Path)
    run(**vars(p.parse_args()))
