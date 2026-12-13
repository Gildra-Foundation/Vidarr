"""Independent, rational-time replay of Retail healing workloads."""

import argparse
import json
import math
from collections import Counter, defaultdict
from fractions import Fraction as Q
from heapq import heappop, heappush
from itertools import count
from pathlib import Path


def read(f):
    return json.loads(Path(f).read_text(), parse_float=Q)


def rate(value):
    # Diminishing returns at each successive rating band.
    return sum(
        Q(m, 10) * max(0, min(value, x) - y)
        for m, y, x in [
            (10, 0, 30),
            (9, 30, 40),
            (8, 40, 50),
            (7, 50, 60),
            (6, 60, 80),
            (5, 80, 200),
        ]
    )


def factors(s, delta):
    h, c = s["spell_haste"], s["spell_crit"]

    def change(v, d, scale):
        return rate(Q(v + d, scale)) - rate(Q(v, scale))

    power = s["spell_power"] + delta.get("gain", 0)
    base = 100 + rate(Q(h["rating_normalized"], 44))
    haste = (100 + h["value"]) * Q(
        base + change(h["rating_normalized"], delta.get("haste", 0), 44), 100 * base
    )
    crit = min(
        Q(1),
        Q(c["value"] + change(c["rating_normalized"], delta.get("crit", 0), 46), 100),
    )
    vers = Q(
        s["versatility_healing_done_bonus"]
        + change(s["versatility"], delta.get("versatility", 0), 54),
        100,
    )
    return power, haste, crit, vers


def replay(book, params, party, holy=None, echo=None, mastery=None):
    power, haste, crit, vers = params
    length = 180 if party else 30
    n = 5 if party else 1
    scale = power * (1 + vers)
    result = Counter()
    casts = Counter()
    missing = [0] * n
    shield = [(0, 0)] * n
    pool = 100
    charges = defaultdict(list)
    hot = {}
    echoes = {}
    marked = [0] * n
    condition, strength, maximum = mastery or (None, 0, 1)
    gust = 0
    events = []
    sequence = count()

    def add(t, kind, action):
        if t <= length:
            heappush(events, (t, kind, next(sequence), action))

    for t in range(0, length, 2):
        add(t, 0, None)
    add(0, 3, None)
    add(length, 4, None)

    def weight(j):
        if condition == "deep":
            return min(Q(1), Q(missing[j], maximum))
        if condition in ("firstHot", "allHots"):
            active = sum(idx == j for idx, _ in hot)
            return min(1, active) if condition == "firstHot" else active
        if condition in ("fullLife", "halfLife"):
            limit = maximum if condition == "fullLife" else Q(maximum, 2)
            return int(maximum - missing[j] < limit)
        if condition == "grace":
            return int(t < marked[j])
        if condition == "halfLight":
            return Q(1, 2)
        return int(condition == "fullLight")

    def heal(target, value, tick=False):
        if mastery:
            value += value * strength * weight(target)
        taken = min(missing[target], value)
        missing[target] -= taken
        result["healed"] += taken
        result["overheal"] += value - taken
        if tick:
            result["periodic"] += taken

    def critical(spell):
        bonus = Q(6, 5) if holy and 1250565 in holy else 1
        return 1 + bonus * min(1, crit + spell.get("critBonus", 0))

    def direct(t, j, value):
        heal(j, value)
        if echo is None or value == 0:
            return
        # An independent queue of future payments per patient. Cancel all
        # old payments and reallocate their exact sum on the existing clock.
        previous = echoes.get(j, {})
        start = min(previous) if previous else t + 2
        count_ticks = 3 if previous else 2
        payment = (sum(previous.values()) + value * echo) / count_ticks
        echoes[j] = {start + 2 * k: payment for k in range(count_ticks)}
        for when in echoes[j]:
            if when not in previous:
                add(when, 1, j)

    def apply(t, idx, spell):
        nonlocal gust
        for j in range(n) if spell.get("group") else [idx]:
            direct(t, j, spell["direct"] * scale * critical(spell))
        if "splash" in spell:
            for j in range(n):
                if idx != j and missing[j]:
                    value = spell["splash"] * scale * critical(spell)
                    result["splash"] += min(value, missing[j])
                    direct(t, j, value)
        if holy and 2050 in holy and (
            spell["id"] == 2061 or (spell["id"] == 596 and 1246517 in holy)
        ):
            charges[2050] = [end - 6 for end in charges[2050] if end > t + 6]
        if "shield" in spell:
            shield[idx] = (spell["shield"] * scale * (1 + strength * weight(idx)), t + 15)
        if condition == "grace":
            if spell["id"] == 194509:
                marked[:] = [t + 15 * Q(60, 100)] * n
            elif spell["id"] in (17, 2061):
                marked[idx] = t + 15
        if condition == "gust" and spell["id"] in (115151, 124682):
            amount = scale * (Q(1, 1000) + strength) * (1 + crit)
            gust += min(amount, missing[idx])
            heal(idx, amount)
        if "periodic" in spell:
            coeff, period, duration = spell["periodic"]
            key = idx, spell["id"]
            step = Q(period, haste)
            tick = hot.get(key, (t + step, None))[0]
            token = next(sequence)
            hot[key] = (tick, token)
            end = t + duration
            while tick < end and tick <= length:
                add(tick, 1, (key, token, tick + step, coeff * scale * (1 + crit)))
                tick += step
            if tick >= end:
                add(
                    end,
                    1,
                    (
                        key,
                        token,
                        None,
                        coeff * scale * (1 + crit) * (1 - Q(tick - end, step)),
                    ),
                )

    prev = 0
    while events:
        t, kind, _, action = heappop(events)
        pool = min(100, pool + Q(t - prev, 2))
        prev = t
        if kind == 0:
            for j in range(n):
                value = (24000 if j == t // 2 % 5 else 5000) if party else 32000
                cap, expires = shield[j]
                used = min(value, cap) if expires > t else 0
                shield[j] = (cap - used, expires)
                result["absorbed"] += used
                result["incoming"] += value
                missing[j] += value - used
        elif kind == 1 and isinstance(action, int):
            heal(action, echoes[action].pop(t), True)
        elif kind == 1:
            key, token, scheduled, hp = action
            if key in hot and hot[key][1] == token:
                heal(key[0], hp, True)
                if scheduled is None:
                    add(t, Q(3, 2), key)
                else:
                    hot[key] = (scheduled, token)
        elif kind == Q(3, 2):
            del hot[action]
        elif kind == 2:
            apply(t, *action)
        elif kind == 3 and t < length:
            delay = Q(1, 4)
            for spell in book:
                sid = spell["id"]
                queue = [r for r in charges[sid] if r > t]
                if (
                    len(queue) >= spell.get("charges", 1)
                    or spell["cost"] > pool
                    or (spell.get("group") and not party)
                ):
                    continue
                if sid == 596 and sum(hp > 0 for hp in missing) < 2:
                    continue
                urgent = 30000
                if "splash" in spell:
                    capacity = spell["splash"] * scale * critical(spell)
                    urgent -= sum(min(hp, capacity) for hp in sorted(missing)[:-1])
                targets = [
                    j
                    for j in range(n)
                    if missing[j] > 0
                    and (not spell.get("urgent") or missing[j] >= urgent)
                    and (spell["direct"] or (j, sid) not in hot)
                    and (
                        not spell.get("shield") or not shield[j][0] or shield[j][1] <= t
                    )
                ]
                if not targets:
                    continue
                idx = max(targets, key=missing.__getitem__)
                if spell.get("cd"):
                    charges[sid] = queue + [(queue[-1] if queue else t) + spell["cd"]]
                casts[str(sid)] += 1
                pool -= spell["cost"]
                result["spent"] += spell["cost"]
                duration = Q(spell["cast"], haste)
                delay = max(Q(3, 4), Q(3, 2 * haste), duration)
                if duration:
                    add(t + duration, 2, (idx, spell))
                else:
                    apply(t, idx, spell)
                break
            add(t + delay, 3, None)
    assert result["healed"] + result["absorbed"] + sum(missing) == result["incoming"]
    return dict(
        seconds=length,
        targets=n,
        casts=dict(casts),
        **({"gust": float(gust), "mastery": dict(key=condition, rate=float(strength), health=maximum)}
           if mastery else {}),
        **({"echo": float(echo)} if echo is not None else {}),
        **({"splash": float(result["splash"]), "holyTalents": holy} if holy is not None else {}),
        mana=float(pool),
        deficit=float(sum(missing)),
        hps=float(Q(result["healed"] + result["absorbed"], length)),
        **{
            k: float(result[k])
            for k in ("incoming", "absorbed", "healed", "periodic", "overheal", "spent")
        },
    )


def diff(a, b):
    return [
        k for k in a if a[k] != b[k] and (k == "casts" or abs(a[k] - b[k]) > 0.000001)
    ]


def compare(folder):
    def source(tag):
        return folder / ("healer-" + tag + ".json")

    books = read(source("books"))
    inputs = read(source("profiles"))
    snapshots = [
        json.loads(source(name).read_bytes()) for name in ("swaps-before", "swaps")
    ]
    rows = []

    def check(bucket, position, expected, old, new):
        if set(old) != set(expected) or set(new) != set(expected):
            raise ValueError("Incomplete trial")
        for value in (old, new):
            if any(
                type(x) not in (int, float) or not math.isfinite(x) or x < 0
                for k, x in value.items()
                if k != "casts"
            ) or not all(type(v) is int and v > 0 for v in value["casts"].values()):
                raise ValueError("Invalid trial value")
        if delta := diff(expected, new):
            raise ValueError(f"{bucket} {position} failed exact replay for {delta}")
        rows.append(
            {
                "group": bucket,
                "position": position,
                "previousDifferences": diff(expected, old),
                "expected": expected,
            }
        )

    if len(inputs) != 7 or {str(r["spec"]) for r in inputs} != set(books):
        raise ValueError("Expected seven healer profiles")
    for src, before, after in zip(inputs, *snapshots, strict=True):
        spec = src["spec"]
        if not before["spec"] == spec == after["spec"]:
            raise ValueError("Different specialization")
        book = books[str(spec)]
        for o, old, new in zip(
            src["options"], before["measured"], after["measured"], strict=True
        ):
            for actual in (old, new):
                if (actual["itemId"], actual["slotType"], actual["currentItemId"]) != (
                    o["item"],
                    o["slot"],
                    o["old"],
                ) or not all(actual["roleGain"][k] == v for k, v in o["delta"].items()):
                    raise ValueError("Different loadout")
            for group, a, b in zip(
                [False, True],
                old["roleGain"]["model"]["trials"],
                new["roleGain"]["model"]["trials"],
                strict=True,
            ):
                for key in ("base", "swap"):
                    params = factors(src["stats"], {} if key == "base" else o["delta"])
                    expected = replay(book, params, group)
                    check(
                        "profiles",
                        [spec, o["slot"], o["item"], group, key],
                        expected,
                        a[key],
                        b[key],
                    )
    if len(rows) != 288:
        raise ValueError("Wrong number of comparisons")
    edge_sets = [read(source(name)) for name in ("boundaries-before", "boundaries")]
    numeric = [
        json.loads(source(name).read_bytes())
        for name in ("boundaries-before", "boundaries")
    ]
    domain = {
        (r["spec"], Q(v, 1000), party)
        for r in inputs
        for party in (True, False)
        for v in (
            500,
            750,
            1000,
            1050,
            1100,
            1125,
            1150,
            1200,
            1250,
            1300,
            1350,
            1400,
            1500,
            1600,
            1750,
            2000,
            2500,
            3000,
            4000,
            5000,
        )
    }
    for old, new, x, y in zip(*edge_sets, *numeric, strict=True):
        if any(old[k] != new[k] for k in ("spec", "factors", "haste", "party")):
            raise ValueError("Different edge input")
        spec, haste, party = new["spec"], new["haste"], new["party"]
        domain.remove((spec, haste, party))
        stats = next(r["stats"] for r in inputs if r["spec"] == spec)
        power, _, crit, vers = factors(stats, {})
        p = new["factors"]
        if (
            p["power"] != power
            or p["haste"] != haste
            or abs(p["crit"] - crit) > Q(1, 10**12)
            or abs(p["vers"] - vers) > Q(1, 10**12)
        ):
            raise ValueError("Wrong edge factors")
        params = tuple(p[k] for k in ("power", "haste", "crit", "vers"))
        expected = replay(books[str(spec)], params, party)
        check(
            "boundaries", [spec, float(haste), party], expected, x["trial"], y["trial"]
        )
    if domain:
        raise ValueError("Incomplete timing coverage")
    print(
        "Matched",
        len(rows),
        "trials. Previous differences",
        Counter(r["group"] for r in rows if r["previousDifferences"]),
    )
    source("timing").write_text(json.dumps(rows, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    compare(parser.parse_args().folder)
