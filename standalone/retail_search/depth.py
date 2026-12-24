"""Independent per-slot enumeration of competing gems and scrolls over two rings."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys
from . import owned
from .mixed import FIELDS, measure
from .ring_lots import SLOTS

GEMS = (240900, 240904, 240908)
SCROLLS = {7967: 243957, 7995: 243985}
SEEDS = {"hunter": 670000000, "mage": 680000000, "fury": 690000000}


def scenario(profiles, name):
    profile, _, data = owned.scenario(profiles, name)
    market = data["market"]
    lots = market["regional"]["auctions"]
    for i, (item, price) in enumerate(
        [(240904, 6300), (240908, 5700), (243985, 7900)], 705
    ):
        lots.append(
            dict(
                id=i,
                item=dict(id=item),
                quantity=1 if i == 705 else 2,
                unit_price=price,
            )
        )
    rows = []
    for changed in [None, *SLOTS]:
        keep = changed != "FINGER_1"
        for g1, e1, g2, e2 in product(
            GEMS if keep else (0, *GEMS),
            tuple(SCROLLS) if keep else (0, *SCROLLS),
            (0, *GEMS),
            (0, *SCROLLS),
        ):
            need = Counter(
                v
                for v in [
                    g1 if not keep or g1 != owned.GEM else 0,
                    g2,
                    SCROLLS.get(e1) if not keep or e1 != owned.ENCHANT else 0,
                    SCROLLS.get(e2),
                ]
                if v
            )
            paid = 70000 if changed else 0
            for item, qty in need.items():
                prices = sorted(
                    a["unit_price"]
                    for a in lots
                    if a["item"]["id"] == item
                    for _ in range(a["quantity"])
                )
                if len(prices) < qty:
                    break
                paid += sum(prices[:qty])
            else:
                if paid > market["budgetCopper"]:
                    continue
                gear = {}
                for j, (slot, key) in enumerate(SLOTS.items()):
                    gem, scroll = [(g1, e1), (g2, e2)][j]
                    gear[key] = (
                        owned.RINGS[2 if slot == changed else j]
                        + (f",gem_id={gem}" if gem else "")
                        + (f",enchant_id={scroll}" if scroll else "")
                    )
                rows.append(
                    dict(
                        gear=gear,
                        purchases={changed: 601} if changed else {},
                        cost=paid,
                        quantities={str(k): v for k, v in need.items()},
                    )
                )
    assert rows[0] == data["rows"][0]
    data["rows"] = rows
    return profile, SEEDS[name], data


if __name__ == "__main__":
    binary, profiles, out = map(lambda p: Path(p).resolve(), sys.argv[1:4])
    for name in sys.argv[4:] or ["hunter"]:
        profile, seed, result = scenario(profiles, name)
        for report in measure(
            binary, profile, result, seed, name, SLOTS, FIELDS + ["set_id"]
        ):
            (out / f"depth_{name}.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n"
            )
