"""Screen weapon order and enchant ranks offline. Verify finalists with SimC."""

import csv
import amethyst
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import approach as movement
from equipped_reference import snapshot
from hunt_reference import args_for, PROFILE
from plate_search import metadata, encode_gear, search
from rage_reference import reference
from ring_batch import read_armor, REVISION

CACHE = Path("tests/mid1_weapons.json")
RANKS = (7982, 7983, 8040, 8041)
ROWS = list(product(RANKS, RANKS, range(2)))
HANDS = {
    "main_hand": (249277, 289, "bonus_id=12806/13335,enchant_id=8041"),
    "off_hand": (
        237847,
        285,
        "bonus_id=8793/8960/12066/12693/13622/9627,enchant_id=7983",
    ),
}


def cache(sim):
    gear = snapshot(sim, "MID1")["gear"]
    result = {}
    for slot in HANDS:
        g = gear[slot]
        if (
            g["unknown_bonus_count"]
            or g["gildra_metadata_version"] != 2
            or g["gildra_no_item_effects"]
        ):
            raise ValueError(slot)
        result[slot] = dict(**metadata(g), level=g["ilevel"], encoded=g["encoded_item"])
    CACHE.write_text(json.dumps(dict(revision=REVISION, hands=result), indent=2) + "\n")


def equipped_trinkets(rows, profile):
    result = []
    for slot, key in (("trinket1", 249343), ("trinket2", 249342)):
        (row,) = [r for r in rows if r["profile"] == "MID1" and r["slot"] == slot]
        if (
            (int(row["id"]), int(row["level"]), row["effects"]) != (key, 289, "1")
            or not row["encoded"].endswith(f",id={key},bonus_id=12806/13335")
            or slot + "=" + row["encoded"] not in profile
        ):
            raise ValueError(slot)
        result.append(
            dict(
                id=key,
                level=int(row["level"]),
                strength=float(row["strength"]),
                armor=float(row["armor"]) + float(row["bonus_armor"]),
                ratings=[
                    float(row[k]) for k in ("crit", "haste", "mastery", "versatility")
                ],
            )
        )
    return result


def lines(keys, full=False):
    pack = json.loads(CACHE.read_text())
    if pack["revision"] != REVISION:
        raise ValueError("Cache revision")
    profile = PROFILE.read_text().splitlines()
    with Path("tests/equipped_items.csv").open() as f:
        rows = list(csv.DictReader(f))
        gear = read_armor(rows, profile)
    armor = list(gear.values())
    trinket_fields = []
    if full:
        for item in equipped_trinkets(rows, profile):
            armor.append(item)
            trinket_fields.extend([item["id"], item["level"]])
    for slot, (key, level, suffix) in HANDS.items():
        w = pack["hands"][slot]
        if (
            (w["id"], w["level"]) != (key, level)
            or not w["encoded"].endswith(f",id={key},{suffix}")
            or slot + "=" + w["encoded"] not in profile
        ):
            raise ValueError(slot)
        gear[slot] = w
    base = [gear[s]["level"] for s in ("wrists", "hands")] + [7967, 7967]
    for i in keys:
        a, b, rev = ROWS[i]
        pair = [b, a] if rev else [a, b]
        yield encode_gear(gear, rev, armor, [*base, *pair, 1245054, *trinket_fields])


def predict(keys, trials=1600, seed=7700783, full=False):
    out = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "4",
            str(trials),
            str(seed),
            "--native",
            "150",
            "--trinket-effects" if full else "--weapon-effects",
            str(PROFILE),
        ],
        input="".join(lines(keys, full)),
        text=True,
    )
    scores = [
        dict(dps=float(dps), se=float(se), n=int(n), seed=seed)
        for dps, se, n in map(str.split, out.splitlines())
    ]
    if any(s["n"] != trials for s in scores):
        raise ValueError("Trials")
    return scores


def sample(i, n, seed, full=False, *, gem=240900, approach=False, targets=1):
    args = args_for(("raid_random", *ROWS[i]))
    if full:
        args.extend(
            s
            for s in PROFILE.read_text().splitlines()
            if s.startswith(("trinket1=", "trinket2="))
        )
    args = [amethyst.replace(s, gem) for s in args]
    if targets != 1:
        args.append(f"desired_targets={targets}")
    if approach:
        args.append(movement.simc())
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=seed - 793150,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=True,
        lining=True,
        trials=n,
    )
    if (
        "talents=" + d["talents"] not in args
        or d["race"] != "pandaren"
        or any(
            (d[b] > 0) != full
            for b in ("alnsight", "alnscorned_essence", "heart_of_ancient_hunger")
        )
        or min(d["masterful_hunt"], d["focused_hunt"]) <= 0
    ):
        raise ValueError(i)
    if approach and (d["movement_starts"] != len(movement.STARTS) or d["charges"] <= 1):
        raise ValueError("Movement")
    return dict(n=n, seed=d["seed"], dps=d["dps"], se=d["se"])


def run(mode):
    full = mode.startswith("full_")
    mode = mode.removeprefix("full_")
    hybrid = mode == "hybrid"
    if mode not in ("hybrid", "reference"):
        raise ValueError(mode)
    result = search(
        range(len(ROWS)),
        (
            (lambda keys: predict(keys, seed=7700785 if full else 7700783, full=full))
            if hybrid
            else None
        ),
        lambda i, n, seed: sample(i, n, seed, full),
        seed=(11000000 if hybrid else 12000000) + (4000000 if full else 0),
        budgets=(500, 2000, 10000),
        reference_n=3000,
        workers=4,
        split=True,
    )
    prefix = "full" if full else "weapon"
    Path(f"{prefix}_{mode}.json").write_text(
        json.dumps(dict(rows=ROWS, **result), indent=2, allow_nan=False) + "\n"
    )
    print(
        mode,
        result["screen_seconds"],
        result["total_seconds"],
        result["final"]["shortlist"],
        result["final"]["remaining"],
    )


if __name__ == "__main__":
    if sys.argv[2] == "cache":
        cache(sys.argv[1])
    else:
        run(sys.argv[2])
