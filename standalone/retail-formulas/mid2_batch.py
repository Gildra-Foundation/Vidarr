"""Full MID2 gear. Only the two weapon enchants and weapon order vary."""

import csv
import amethyst
import json
from itertools import product
from pathlib import Path
import subprocess
import sys
import approach as movement
from equipped_reference import snapshot, SLOTS, REVISION
from mid2_reference import PROFILE, reference
from plate_search import metadata, encode_gear, search, audit, measure

CACHE = Path("tests/mid2_native.json")
ROWS = list(product((0, 8688, 8689), (0, 8688, 8689), range(2)))
LIMITS = (500, 2000, 10000)
SEEDS = {"hybrid": 22000000, "reference": 23000000}
MODEL = 7700790


def cache(sim):
    gear = snapshot(sim, "MID2")["gear"]
    result = {}
    for slot, g in gear.items():
        if g["unknown_bonus_count"] or g["gildra_metadata_version"] != 2:
            raise ValueError(slot)
        result[slot] = dict(**metadata(g), level=g["ilevel"], encoded=g["encoded_item"])
    CACHE.write_text(json.dumps(dict(revision=REVISION, items=result), indent=2) + "\n")


def load():
    data = json.loads(CACHE.read_text())
    items = data["items"]
    if data["revision"] != REVISION or set(items) != set(SLOTS):
        raise ValueError("Invalid snapshot")
    profile = PROFILE.read_text().splitlines()
    with Path("tests/equipped_items.csv").open() as f:
        baseline = [r for r in csv.DictReader(f) if r["profile"] == "MID2"]
    for slot, r in zip(SLOTS, baseline, strict=True):
        w = items[slot]
        if (slot, w["id"], w["level"], w["encoded"]) != (
            r["slot"],
            int(r["id"]),
            int(r["level"]),
            r["encoded"],
        ) or slot + "=" + w["encoded"] not in profile:
            raise ValueError(slot)
    return items


def lines(keys):
    items = load()
    armor = [items[k] for k in SLOTS[:-2]]
    for i in keys:
        a, b, rev = ROWS[i]
        yield encode_gear(
            items, rev, armor, [331, 0, 7967, 7967, *([b, a] if rev else [a, b]), 0]
        )


def predict(keys):
    out = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "4",
            "1600",
            str(MODEL),
            "--native",
            "150",
            "--mid2",
            str(PROFILE),
        ],
        input="".join(lines(keys)),
        text=True,
    )
    return [
        dict(dps=float(d), se=float(se), n=int(n), seed=MODEL)
        for d, se, n in map(str.split, out.splitlines())
    ]


def options(i):
    a, b, rev = ROWS[i]
    p = dict(s.split("=", 1) for s in PROFILE.read_text().splitlines() if "=" in s)
    args = [k + "=" + p[k] for k in ("race", "talents", "omnium_talents", *SLOTS[:-2])]
    hands = [
        p[k].removesuffix(",enchant_id=8689") + (f",enchant_id={v}" if v else "")
        for k, v in zip(SLOTS[-2:], (a, b), strict=True)
    ]
    if rev:
        hands.reverse()
    return args + [k + "=" + v for k, v in zip(SLOTS[-2:], hands, strict=True)]


def sample(i, n, seed, *, gem=240900, approach=False, targets=1):
    args = options(i)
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
        lining=True,
        trials=n,
    )
    if (
        "talents=" + d["talents"] not in args
        or "race=" + d["race"] not in args
        or min(
            d[k]
            for k in ("perfected_guillotine", "devour_morsel", "rune_of_unleashed_fire")
        )
        <= 0
    ):
        raise ValueError(i)
    if approach and (d["movement_starts"] != len(movement.STARTS) or d["charges"] <= 1):
        raise ValueError("Movement")
    return dict(n=n, seed=d["seed"], dps=d["dps"], se=d["se"])


def run(mode):
    result = search(
        range(len(ROWS)),
        predict if mode == "hybrid" else None,
        sample,
        seed=SEEDS[mode],
        budgets=LIMITS,
        reference_n=3000,
        workers=4,
        split=True,
    )
    Path(f"mid2_{mode}.json").write_text(
        json.dumps(dict(rows=ROWS, **result), indent=2, allow_nan=False) + "\n"
    )
    print(
        mode,
        result["screen_seconds"],
        result["total_seconds"],
        result["final"]["shortlist"],
        result["final"]["remaining"],
    )


def replay(mode):
    r = json.loads(Path(f"mid2_{mode}.json").read_text())
    if list(map(tuple, r["rows"])) != ROWS:
        raise ValueError("Grid")
    scores = {int(k): v for k, v in r["scores"].items()}
    if list(scores) != list(range(len(ROWS))) or any(
        (row["n"], row["seed"])
        != ((1600, MODEL) if mode == "hybrid" else (3000, SEEDS[mode] + i))
        for i, row in scores.items()
    ):
        raise ValueError("Trials")
    if mode == "hybrid" and predict(scores) != list(scores.values()):
        raise ValueError("Rust replay")
    if sorted(scores, key=lambda i: -scores[i]["dps"])[:5] != r["final"]["shortlist"]:
        raise ValueError("Shortlist")
    audit(r["final"], LIMITS, SEEDS[mode] + len(ROWS), split=True)
    r["scores"] = scores
    return r


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(
            measure(replay("hybrid"), replay("reference"), ROWS.index((8689, 8689, 0)))
        )
    elif sys.argv[2] == "cache":
        cache(sys.argv[1])
    else:
        run(sys.argv[2])
