"""Generate joint purchase controls at increasing slot counts, not an optimality claim."""

import argparse
import json
from pathlib import Path
from .fury_combinations import BUDGET, order, singletons


def joint(rows, limit, weight):
    # The single-item scores only select fixtures. Rebuild and fight each full
    # loadout separately. The maximal-width control prioritizes affordability.
    def key(r):
        if weight is None:
            return (r["cost"], *order(r))
        return (weight * r["cost"] / BUDGET - r["ratio"], *order(r))

    slots, items, lots = set(), set(), set()
    cost = 0
    chosen = []
    for r in sorted(rows, key=key):
        slot, _, lot, price, item = r["parts"][0]
        if slot in slots or item in items or lot in lots or cost + price > BUDGET:
            continue
        if price <= 0 or r["cost"] != price or r["realm"] != rows[0]["realm"]:
            raise ValueError("invalid single purchase")
        slots.add(slot)
        items.add(item)
        lots.add(lot)
        cost += price
        chosen.append(r)
        if len(chosen) == limit:
            break
    if len(chosen) < 3:
        raise ValueError("not enough gear")
    chosen.sort(key=lambda r: r["parts"][0][0])
    return dict(
        realm=rows[0]["realm"],
        kind="joint",
        cost=cost,
        commands=[r["commands"][0] for r in chosen],
        parts=[r["parts"][0] for r in chosen],
    )


def generate(path):
    for rows in singletons(path).values():
        seen = set()
        for limit, weight in [(3, 0), (4, 0.05), (6, 0.2), (9, 0.5), (16, None)]:
            receipt = joint(rows, limit, weight)
            key = tuple(receipt["commands"])
            if key in seen:
                raise ValueError("duplicate control")
            seen.add(key)
            yield receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("rank", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    rows = list(generate(a.rank))
    with a.output.open("w") as f:
        for r in rows:
            print(json.dumps(r, separators=(",", ":")), file=f)
