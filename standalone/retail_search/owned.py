"""Price retained and replaced ring enhancements using independent physical stock."""

from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
from .mixed import MANIFEST, WORKERS, FIELDS, measure
from .ring_lots import SLOTS

CASES = {
    "fury": (72, 1, "Warrior_Fury", 640000000),
    "mage": (64, 8, "Mage_Frost", 650000000),
    "hunter": (254, 3, "Hunter_Marksmanship", 660000000),
}
RINGS = [
    "ritual_binders_ring,id=159459,bonus_id=12854/13750",
    "sickening_signet_of_atroxus,id=252258,bonus_id=12854/13750",
    "apex_brutes_claw_ring,id=268252,bonus_id=13750/13848",
]
GEM = 240900
SCROLL = 243957
ENCHANT = 7967


def scenario(profiles, name):
    spec, cls, tag, seed = CASES[name]
    profile = profiles / f"MID2_{tag}.simc"
    market = dict(
        budgetCopper=100000,
        auctions=[
            dict(
                id=601,
                item=dict(id=268252, bonus_lists=[13750, 13848]),
                quantity=1,
                buyout=70000,
            )
        ],
        regional=dict(
            auctions=[
                dict(id=i, item=dict(id=item), quantity=1, unit_price=price)
                for i, (item, price) in enumerate(
                    [(GEM, 9000), (SCROLL, 11000), (GEM, 5000), (SCROLL, 7000)], 701
                )
            ]
        ),
    )
    rows = []
    for changed in [None, *SLOTS]:
        for first, second in product(
            [True] if changed != "FINGER_1" else [False, True], [False, True]
        ):
            for left, right in product(
                [True] if changed != "FINGER_1" else [False, True], [False, True]
            ):
                gems = [first, second]
                enchants = [left, right]
                retained = int(changed != "FINGER_1")
                quantities = {
                    GEM: sum(gems) - retained,
                    SCROLL: sum(enchants) - retained,
                }
                cost = 70000 if changed else 0
                for item, qty in quantities.items():
                    prices = sorted(
                        a["unit_price"]
                        for a in market["regional"]["auctions"]
                        if a["item"]["id"] == item
                    )
                    assert len(prices) >= qty
                    cost += sum(prices[:qty])
                if cost > market["budgetCopper"]:
                    continue
                gear = {}
                for j, (slot, key) in enumerate(SLOTS.items()):
                    gear[key] = (
                        RINGS[2 if changed == slot else j]
                        + (f",gem_id={GEM}" if gems[j] else "")
                        + (f",enchant_id={ENCHANT}" if enchants[j] else "")
                    )
                rows.append(
                    dict(
                        gear=gear,
                        purchases={changed: 601} if changed else {},
                        cost=cost,
                        quantities={str(k): v for k, v in quantities.items() if v},
                    )
                )
    return (
        profile,
        seed,
        dict(
            spec=spec,
            classId=cls,
            specSlug=tag.split("_")[1].lower(),
            selectedSlots=list(SLOTS),
            profile=profile.name,
            sha256=sha256(profile.read_bytes()).hexdigest(),
            market=market,
            build=MANIFEST["build"],
            revision=MANIFEST["revision"],
            workers=WORKERS,
            rows=rows,
        ),
    )


if __name__ == "__main__":
    binary, profiles, out = map(lambda p: Path(p).resolve(), sys.argv[1:4])
    for name in sys.argv[4:] or CASES:
        profile, seed, result = scenario(profiles, name)
        for report in measure(
            binary, profile, result, seed, name, SLOTS, FIELDS + ["set_id"]
        ):
            (out / f"owned_{name}.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n"
            )
