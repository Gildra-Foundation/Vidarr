"""Price whole buyout lots for base items and score bounded, eligible equipment choices."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
import json
import math
import statistics

from calibrate import SLOTS

COPPER_PER_GOLD = 10_000


def positive_int(n):
    return type(n) is int and n > 0


@dataclass(frozen=True, order=True)
class Lot:
    id: int
    copper: int
    quantity: int


def base_item(payload):
    if set(payload) == {"id"}:
        return payload["id"], "baseBuyout"
    return None, "nonBasePayload"


class Buyouts:
    def __init__(self, rows, resolve=base_item):
        self.indexed = None
        self.by_item = defaultdict(list)
        self.drops = {}
        self.counts = Counter()
        seen = {}
        for row in rows:
            lot_id = row["id"]
            if not positive_int(lot_id):
                raise ValueError(f"Invalid auction ID {lot_id}")
            if lot_id in seen:
                # Blizzard can repeat one listing in a single snapshot. Compare
                # only collisions and keep JSON booleans distinct from numbers.
                if json.dumps(row, sort_keys=True) != json.dumps(seen[lot_id], sort_keys=True):
                    raise ValueError(f"Conflicting auction ID {lot_id}")
                continue
            seen[lot_id] = row
            item = row["item"]
            if not positive_int(item.get("id")):
                raise ValueError("Invalid item ID")
            identity, kind = resolve(item)
            if identity is None:
                self.counts[kind] += 1
                continue
            price = row.get("buyout", 0)
            if type(price) is not int or price < 0 or not positive_int(row["quantity"]):
                raise ValueError(f"Invalid quantity or price for lot {lot_id}")
            if not price:
                self.counts["bidOnly"] += 1
                continue
            self.by_item[identity].append(Lot(lot_id, price, row["quantity"]))
            self.counts[kind] += 1
        self.quote = lru_cache(maxsize=2048)(self._quote)

    def _quote(self, item, count):
        # Capped 0/1 knapsack. A buyout pays for the entire stack exactly once.
        if not positive_int(count):
            raise ValueError("Expected a positive copy count")
        if item in self.drops:
            return 0, ()
        if self.indexed is not None and count <= 2:
            entry = self.indexed.get(item)
            lots = self.by_item.get(item)
            if not lots:
                return None
            if entry and lots is entry[0]:
                return entry[count]
        best = [None] * (count + 1)
        best[0] = (0, ())
        for lot in self.by_item.get(item, ()):
            for used in range(count - 1, -1, -1):
                if best[used] is None:
                    continue
                price, ids = best[used]
                dest = min(count, used + lot.quantity)
                trial = price + lot.copper, tuple(sorted((*ids, lot.id)))
                if best[dest] is None or trial < best[dest]:
                    best[dest] = trial
        return best[count]

    def receipt(self, gear, owned, budget):
        missing = Counter(i for i in gear.values() if i) - owned
        price = 0
        ids = []
        for item, amount in missing.items():
            quote = self.quote(item, amount)
            if quote is None:
                return None
            price += quote[0]
            if price > budget:
                return None
            ids.extend(quote[1])
        return price, tuple(sorted(ids))


def equipment(engine, profile):
    if engine == "paladin":
        return dict(profile["gear"])
    reverse = {v: k for k, v in SLOTS.items()}
    reverse[SLOTS["ranged"]] = "ranged"
    return {reverse[r["slot"]]: r["id"] for r in profile["gear_slots"]}


def with_gear(engine, profile, gear):
    if engine == "paladin":
        return dict(profile, gear=gear)
    out = dict(profile, gear_slots=[dict(slot=SLOTS[k], id=v) for k, v in gear.items() if v])
    out.pop("gear", None)  # The native bridge reconstructs it from the explicit slots.
    return out


class EquipLimits:
    """Cross-slot restrictions from the market catalog; slot choices are prevalidated."""
    def __init__(self, records):
        self.records = records

    def valid(self, gear):
        counts = Counter(i for i in gear.values() if i)
        for i, n in counts.items():
            if self.records[i].get("unique") and n > 1:
                return False
        groups = [self.records[i].get("limitCategory", 0) for i in gear.values() if i]
        if len([g for g in groups if g]) != len({g for g in groups if g}):
            return False
        main = self.records.get(gear.get("main_hand"), {})
        return not (main.get("handType") == 4 and gear.get("off_hand"))


def exhaustive(scorer, engine, profile, options, market, limits, budget, priority=None, on_result=None):
    """Simulate each affordable assignment in the supplied, class-eligible domain."""
    if type(budget) is not int or budget < 0:
        raise ValueError("Expected a nonnegative copper budget")
    original = equipment(engine, profile)
    if not limits.valid(original):
        raise ValueError("Invalid baseline equipment")
    before = scorer.score(engine, profile)
    base_dps = statistics.mean(before["scores"])
    owned = Counter(i for i in original.values() if i)
    options = dict(options)
    implicit_offhand = ("off_hand" not in options and original.get("off_hand")
                        and any(limits.records.get(i, {}).get("handType") == 4 for i in options.get("main_hand", ())))
    if implicit_offhand:
        options["off_hand"] = [0]
    slots = list(options)
    keys = [tuple(dict.fromkeys((original.get(s, 0), *options[s]))) for s in slots]
    if any(s not in SLOTS or s == ("ranged" if engine == "paladin" else "relic") for s in slots):
        raise ValueError("Unknown or aliased search slot")
    if priority:
        for index, (slot, ids) in enumerate(zip(slots, keys, strict=True)):
            keys[index] = tuple(sorted(ids, key=lambda i: (-priority(slot, i), i)))
    counts = Counter()
    best = None
    value = None
    for choice in product(*keys):
        gear = dict(original, **dict(zip(slots, choice, strict=True)))
        if (implicit_offhand and not gear["off_hand"]
                and limits.records.get(gear["main_hand"], {}).get("handType") != 4):
            continue
        if not limits.valid(gear):
            counts["incompatible"] += 1
            continue
        receipt = market.receipt(gear, owned, budget)
        if receipt is None:
            counts["unavailableOrOverBudget"] += 1
            continue
        cost, lot_ids = receipt
        if all(i == original.get(s, 0) for s, i in zip(slots, choice, strict=True)):
            scored = before
        else:
            scored = scorer.score(engine, with_gear(engine, profile, gear))
        dps = statistics.mean(scored["scores"])
        gain = dps - base_dps
        efficiency = gain * COPPER_PER_GOLD / cost if cost else None
        row = dict(choice=choice, copper=cost, lots=lot_ids, dps=dps, gain=gain,
                   gainPerGold=efficiency, unresolved=scored["unresolved"],
                   unresolvedSets=scored.get("unresolvedSets", []), unmodeledStats=scored.get("unmodeledStats", {}))
        # Equal results favor the cheaper receipt, then stable item IDs.
        dps_key = (-dps, cost, choice)
        if best is None or dps_key < best[0]:
            best = dps_key, row
        if efficiency is not None and efficiency > 0:
            value_key = (-efficiency, -dps, cost, choice)
            if value is None or value_key < value[0]:
                value = value_key, row
        counts["scored"] += 1
        if on_result:
            on_result(row, best[1], value[1] if value else None)
    if not best or not math.isfinite(best[1]["dps"]):
        raise ValueError("Missing or invalid baseline result")
    return dict(slots=slots, baselineDps=base_dps, bestDps=best[1], bestValue=value[1] if value else None,
                counts=dict(counts), fights=counts["scored"] * profile["iterations"])
