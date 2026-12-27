"""Enumerate affordable gear pairs using observed first-pass responses.

Scores in this module are *only* for proposing outfits. The final candidate
list is always re-evaluated in combat with both replacements applied.
"""

from itertools import combinations
from math import isfinite, log
from typing import NamedTuple

from .fury90_pairs import coverage, pack, stream
from .fury_slot_combat import PLATE


class Proposal(NamedTuple):
    cost: int
    score: int
    picks: tuple


def signal(ratio):
    # Addition in fixed point keeps dominance and ties stable across both
    # languages, including after combining groups in a different order.
    if not isfinite(ratio) or ratio <= 0:
        raise ValueError("invalid projection")
    return round(1_000_000_000 * log(ratio))


def state(p):
    # Ordered pair of per-slot inputs is a conservative equivalence class.
    # No merging on matching DPS, item level or total stat budget.
    item = p.item
    if item is None:
        return p.command
    return (
        item.ident if p.slot in PLATE else None,
        item.strength,
        item.ratings,
        item.armor,
        item.weapon,
    )


def shared_count(picks, category):
    return (
        sum(p.equip.get("limitCategoryId") == category for p in picks)
        if category
        else 0
    )


def read_front(lines, row, groups, values, category, tag=None):
    header = next(lines).split()
    if header[0] != "states":
        raise ValueError("missing pair states")
    direct, native, n = map(int, header[1:])
    if not (
        int(row["direct"] > 0) <= direct <= row["direct"]
        and native == row["native"]
        and int(row["affordable"] > 0) <= n <= row["affordable"]
    ):
        raise ValueError("inconsistent pair counts")
    row.update(direct_classes=direct, frontier=n)
    left, right = groups[row["left"]], groups[row["right"]]
    width = max((tag(p) for p in right), default=0) + 1 if tag else 1
    result = []
    prev = {}
    for _ in range(n):
        k, cost, score, i, j = map(int, next(lines).split())
        if min(i, j) < 0:
            raise ValueError("invalid offer index")
        picks = left[i], right[j]
        kind = 2 * shared_count(picks, category) + int(
            any(p.item is None for p in picks)
        )
        if tag:
            kind += 6 * (tag(left[i]) * width + tag(right[j]))
        if (
            k != kind
            or score != sum(values[p.command] for p in picks)
            or (k in prev and (cost <= prev[k][0] or score <= prev[k][1]))
        ):
            raise ValueError("invalid pair frontier")
        prev[k] = (cost, score)
        result.append(Proposal(cost, score, picks))
    if bool(row["native"]) != any(k % 2 for k in prev) or bool(row["direct"]) != any(
        k % 2 == 0 for k in prev
    ):
        raise ValueError("lost effect branch")
    return result


def project(exe, base, offers, values, category, tag=None):
    groups, payload = pack(base, offers)
    payload.append(category)
    for group in groups.values():
        classes = {}
        for p in group:
            cls = classes.setdefault(state(p), len(classes))
            payload.extend((values[p.command] % (1 << 64), cls))
            if tag:
                payload.append(tag(p))
    lines = stream(exe, payload, "--catalogs" if tag else "--project")
    for x, y in combinations(range(len(groups)), 2):
        row, high = coverage(base, groups, x, y, next(lines))
        front = read_front(lines, row, groups, values, category, tag)
        yield row, high, front
    if next(lines, None) is not None:
        raise ValueError("extra projection records")
