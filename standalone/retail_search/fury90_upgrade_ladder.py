"""Price improvements on the actual three final jewelry hosts.

Gem eligibility is symmetric wherever the archive has a free prismatic socket.
Ring enchant eligibility depends on the replacement. Keep those price ladders
separate until total demand for each commodity is known.
"""

from bisect import bisect_right
from itertools import product

from .fury90_bundles import group, frontier
from .fury90_gems import HOSTS, BUDGET, pool, quote
from .fury90_projection import signal

SHIFT = {s: 8 * i for i, s in enumerate(HOSTS)}


def pareto(rows):
    # Compare item keys only for exact ties at a given price.
    best = {}
    for cost, value, parts in rows:
        prev = best.get(cost)
        if (
            prev is None
            or value > prev[0]
            or (
                value == prev[0]
                and tuple(v.key for v in parts) < tuple(v.key for v in prev[1])
            )
        ):
            best[cost] = value, parts
    highest = None
    for cost in sorted(best):
        value, parts = best[cost]
        if highest is None or value > highest:
            highest = value
            yield cost, value, parts


def scroll_frontier(left, right, changed, weights):
    """Separate rows touching a purchased ring from rows touching neither."""
    buckets = [[], []]
    for pair in product((None, *left), (None, *right)):
        chosen = tuple(v for v in pair if v is not None)
        if len(chosen) == 2 and chosen[0].item == chosen[1].item:
            if chosen[0].units != chosen[1].units:
                raise ValueError("conflicting regional price ladders")
            cost = chosen[0].units[1]
        else:
            cost = sum(v.units[0] for v in chosen)
        if cost is None or cost > BUDGET:
            continue
        value = sum(
            sum(x * y for x, y in zip((v.strength, *v.ratings), weights, strict=True))
            for v in chosen
        )
        buckets[any(v.slot in changed for v in chosen)].append((cost, value, chosen))
    return [*pareto(buckets[0]), *pareto(buckets[1])]


class Ladders:
    def __init__(self, root, snapshot, groups, weights, base):
        if not (base > 0 and len(weights) == 5 and min(weights) > 0):
            raise ValueError("unsupported local response")
        self.root = root
        self.snapshot = snapshot
        self.groups = groups
        self.weights = weights
        self.base = base
        self.cache = {}
        self.scrolls = {}
        self.current = {
            s: tuple(v for v in pool(root, snapshot).values() if v.slot == s)
            for s in HOSTS
        }

    def hosts(self, signature):
        result = {}
        changed = set()
        for slot in HOSTS:
            tag = (signature >> SHIFT[slot]) & 255
            if tag:
                changed.add(slot)
                result[slot] = self.groups[tag - 1]
            else:
                result[slot] = self.current[slot]
        return result, changed

    def build(self, signature):
        hosts, changed = self.hosts(signature)
        sockets = []
        enchants = []
        gem_ids = set()
        for slot, goods in hosts.items():
            if any(v.slot != slot or v.kind not in ("gem", "enchant") for v in goods):
                raise ValueError("different enhancement host")
            gems = {v for v in goods if v.kind == "gem"}
            if gems:
                if gems != {v for v in self.current[slot] if v.kind == "gem"}:
                    raise ValueError("different gem rules or ratings")
                gem_ids.update(v.item for v in gems)
                sockets.append(slot)
            scrolls = [v for v in goods if v.kind == "enchant"]
            if any(v.category or slot == "NECK" for v in scrolls):
                raise ValueError("unsupported enchantment rules")
            if slot != "NECK":
                enchants.append(scrolls)
        if any(v.item in gem_ids for row in enchants for v in row):
            raise ValueError("overlapping enhancement stock")
        # Prefer assigning a gem to a replacement when the same aggregate
        # vector has interchangeable placements. Retained-only rows have their
        # own search, and must not dominate the only incoming enhancement.
        sockets.sort(key=lambda slot: slot not in changed)
        gems = group(self.root, self.snapshot, "gem", len(sockets))
        available = [
            (p, value, tuple(gems.decode(code, sockets)))
            for p, value, code in frontier(gems, self.weights, True)
        ]
        rings = signature >> SHIFT["FINGER_1"]
        if rings not in self.scrolls:
            self.scrolls[rings] = scroll_frontier(*enchants, changed, self.weights)
        items = []
        for gp, gs, g in available:
            for ep, es, e in self.scrolls[rings]:
                if gp + ep <= BUDGET and any(v.slot in changed for v in g + e):
                    items.append((gp + ep, gs + es, g + e))
        costs = []
        options = []
        for cost, value, parts in pareto(items):
            choice = quote(parts)
            if choice.cost != cost:
                raise ValueError("different basket after repricing")
            costs.append(cost)
            options.append((signal(1 + value / (1000 * self.base)), choice))
        return costs, options

    def best(self, signature, remaining):
        if not signature:
            return None
        if signature not in self.cache:
            self.cache[signature] = self.build(signature)
        costs, options = self.cache[signature]
        idx = bisect_right(costs, remaining)
        return options[idx - 1] if idx else None
