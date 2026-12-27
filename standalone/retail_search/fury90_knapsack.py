"""Combine complete groups of dependent slots under one copper budget.

The optimizer is exact for an additive log projection of observed single-item
responses and one pre-screened enhancement basket. It does NOT equate this to
combat DPS. Every emitted outfit is re-equipped for a separate combat pass.
"""

from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache

from .fury90_gems import HOSTS
from .fury90_inputs import BUDGET, quote
from .fury90_outfits import Outfit
from .fury90_projection import Proposal, project, shared_count, signal

PAIRED = (
    ("MAIN_HAND", "OFF_HAND"),
    ("TRINKET_1", "TRINKET_2"),
    ("FINGER_1", "FINGER_2"),
)
MASK = {s: 1 << i for i, s in enumerate(HOSTS)}


def blocks(base, offers):
    """Prove separability except for a single cross-group category.

    Within a group the physical enumerator checks both purchases together.
    Refuse to optimize through unknown dependencies between groups.
    """
    slots = {r["slotType"] for r in base}
    groups = [g for g in PAIRED if set(g) <= slots]
    single = slots - set(s for g in groups for s in g)
    groups.extend((s,) for s in sorted(single))
    groups.sort(key=lambda g: any(s in MASK for s in g))
    linked = {slot: g for g in groups for slot in g}
    limits = {}
    categories = defaultdict(set)
    connections = {}
    for slot, eq in [(v["slotType"], v) for v in base] + [
        (p.slot, p.equip) for p in offers
    ]:
        group = linked[slot]
        if connections.setdefault(eq["itemId"], group) != group:
            raise ValueError("item spans independent groups")
        cat = eq.get("limitCategoryId")
        if cat:
            if limits.setdefault(cat, eq["limitQuantity"]) != eq["limitQuantity"]:
                raise ValueError("inconsistent category")
            categories[cat].add(group)
    shared = [k for k, v in categories.items() if len(v) > 1]
    if not shared:
        return groups, 0, 0
    if len(shared) != 1 or any(v.get("limitCategoryId") in shared for v in base):
        raise ValueError("unsupported cross-group restrictions")
    return groups, shared[0], limits[shared[0]]


def mask(picks):
    return sum(MASK.get(p.slot, 0) for p in picks)


def pareto(points):
    """Return price-sorted points that strictly improve the score."""
    result = []
    for p in sorted(points, key=lambda x: (x.cost, -x.score)):
        if not result or p.score > result[-1].score:
            result.append(p)
    return result


def baskets(rows, ratios):
    """Only whole, already priced baskets are reusable. Never sum separate
    gem prices or reuse a host that has left the final outfit."""
    options = []
    for key, plan in rows.items():
        if plan.enhancements and not plan.picks:
            choice = plan.enhancements
            blocked = mask({v.slot: v for v in choice.selected}.values())
            options.append((blocked, choice.cost, signal(ratios[key]), choice))

    @lru_cache(maxsize=1 << len(HOSTS))
    def ladder(changed):
        costs = [0]
        values = [(0, None)]
        for blocked, price, score, choice in sorted(
            options, key=lambda t: (t[1], -t[2])
        ):
            if not changed & blocked and score > values[-1][0]:
                costs.append(price)
                values.append((score, choice))
        return costs, values

    def best(changed, budget):
        costs, values = ladder(changed)
        return values[bisect_right(costs, budget) - 1]

    return best


def complete(front, enhancement, changed=None):
    """Highest predicted score with retained upgrades, breaking ties on cost."""
    result = None
    for p in front:
        bonus, choice = enhancement(
            mask(p.picks) if changed is None else changed, BUDGET - p.cost
        )
        rank = (p.score + bonus, -p.cost - (choice.cost if choice else 0))
        if result is None or rank > result[0]:
            result = rank, p, choice
    return result


def combine(groups, by_group, category, limit, signature=mask):
    """Multiple-choice knapsack, one legal placement per group. No cap
    on the price frontier and no pruning between different dependencies."""
    states = {(0, 0, 0): [Proposal(0, 0, ())]}
    for group in groups:
        options = defaultdict(list)
        options[0, 0, 0].append(Proposal(0, 0, ()))
        for p in by_group[group]:
            k = (len(p.picks), shared_count(p.picks, category), signature(p.picks))
            options[k].append(p)
        options = {k: pareto(v) for k, v in options.items()}
        updated = defaultdict(dict)
        for (depth, used, changed), left in states.items():
            for (size, extra, removed), right in options.items():
                if used + extra > limit:
                    continue
                dest = updated[depth + size, used + extra, changed | removed]
                for ac, av, ap in left:
                    if ac + right[0].cost > BUDGET:
                        break
                    for bc, bv, bp in right:
                        cost = ac + bc
                        if cost > BUDGET:
                            break
                        score = av + bv
                        prev = dest.get(cost)
                        if prev is None or score > prev[0]:
                            dest[cost] = score, ap, bp
        # Construct complete pick tuples only for undominated costs. Every
        # future group sees the same category, depth and host dependencies.
        states = {}
        for key, prices in updated.items():
            if prices:
                front = states[key] = []
                for cost in sorted(prices):
                    score, ap, bp = prices[cost]
                    if not front or score > front[-1].score:
                        front.append(Proposal(cost, score, ap + bp))
    return states


def plan(base, offers, rows, first, exe, market=None):
    groups, category, limit = blocks(base, offers)
    linked = {s: g for g in groups for s in g}
    proposals = {}
    coverage = []
    values = {}
    by_group = defaultdict(list)
    for p in offers:
        key = (p.command,)
        if key not in rows:
            raise ValueError("missing single-slot response")
        values[p.command] = signal(first[key])
        by_group[linked[p.slot]].append(Proposal(p.lots[0][0], values[p.command], (p,)))
    upgrade = baskets(rows, first)

    def propose(picks, choice, reason):
        receipt = quote(base, picks)
        if not receipt:
            raise ValueError("infeasible proposed basket")
        plan = Outfit(picks, receipt[1], choice)
        key = plan.commands
        if key not in proposals or plan.cost < proposals[key][0].cost:
            proposals[key] = (plan, set())
        proposals[key][1].add(reason)

    for row, high, front in project(
        exe, base, offers, values, category, market.tag if market else None
    ):
        coverage.append(row)
        if not front:
            continue
        if linked[row["left"]] == linked[row["right"]]:
            by_group[linked[row["left"]]].extend(front)
        propose(high, None, "level")
        # Score the strongest projected bare pair in each coverage branch;
        # otherwise an unsupported proc can vanish behind a static candidate.
        for native, label in ((False, "static"), (True, "effect")):
            branch = [
                p for p in front if any(x.item is None for x in p.picks) == native
            ]
            if branch:
                top = max(branch, key=lambda p: (p.score, -p.cost))
                propose(top.picks, None, label)
        _, top, choice = complete(front, upgrade)
        propose(top.picks, choice, "budget")
        if market and (row["left"] in MASK or row["right"] in MASK):
            upgraded = market.complete(front)
            if upgraded:
                _, p, choice = upgraded
                propose(p.picks, choice, "incoming_pair")

    winners = {}
    enhanced = {}
    states = combine(
        groups, by_group, category, limit, market.signature if market else mask
    )
    for (depth, _, changed), front in states.items():
        if market and changed:
            candidate = market.complete(front, changed)
            if candidate:
                k = depth, mask(candidate[1].picks)
                if k not in enhanced or candidate[0] > enhanced[k][0]:
                    enhanced[k] = candidate
        if depth:
            candidate = complete(
                front, upgrade, mask(front[0].picks) if market else changed
            )
            if depth not in winners or candidate[0] > winners[depth][0]:
                winners[depth] = candidate
    for _, p, choice in winners.values():
        propose(p.picks, choice, "depth")
    for _, p, choice in enhanced.values():
        propose(p.picks, choice, "incoming_depth")
    return proposals, coverage
