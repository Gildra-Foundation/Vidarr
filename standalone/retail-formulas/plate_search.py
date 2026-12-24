"""Pandaren MID1 plate control. No activated items, glove proc or embellishment."""

import argparse
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from plate_reference import PLATE, options
from rage_reference import profile_args
from source import REVISION

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.search import search
from retail_search.audit import audit
from retail_search.quality import measure, slot_gains

PROFILE = Path("../fury-poc/inputs/MID1.simc")
CACHE = Path("tests/plate_gear.json")
OUTPUT = Path("plate_search.json")
SLOTS = ("back", "neck", "finger1")
BACK = (260312, 249370, 249974, 249335, 193712, 258575, 251161, 250010)
NECK = (250247, 251096, 249337)
RING = (249369, 193708, 49812, 249336)
ROWS = list(product((0, 1), BACK, NECK, RING))
SEED = 7756000
N = 800
SECONDS = 120
RUNS = {"hybrid": (11500000, (500, 2000, 10000)), "full": (11600000, (10000,))}


def sample(sim, i, n, seed):
    main, *items = ROWS[i]
    args = options(4, main, False) + [
        f"{slot}=,id={key},ilevel=289" for slot, key in zip(SLOTS, items, strict=True)
    ]
    profile = [s for s in profile_args(True, args) if not s.startswith("gear_")]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sim,
                *profile,
                *args,
                "debug=0",
                f"max_time={SECONDS if n else 1}",
                f"iterations={max(2,n+1)}",
                f"seed={seed}",
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    (p,) = doc["sim"]["players"]
    if (
        doc["git_revision"] != REVISION
        or doc["sim"]["options"]["seed"] != seed
        or "talents=" + p["talents"] not in args
        or p["race"] != "pandaren"
    ):
        raise ValueError("Unexpected SimC profile")
    gear = p["gear"]
    for slot, key in zip(SLOTS, items, strict=True):
        if (gear[slot]["id"], gear[slot]["ilevel"]) != (key, 289):
            raise ValueError(slot)
    if sum(g["set_id"] == 1990 for g in gear.values()) != 4 or any(
        g["unknown_bonus_count"]
        or not g["gildra_no_item_effects"]
        or g["gildra_metadata_version"] != 2
        for g in gear.values()
    ):
        raise ValueError("Unexpected bonuses or item effects")
    if not n:
        return gear
    d = p["collected_data"]["dps"]
    if d["count"] != n:
        raise ValueError("Trial count")
    return dict(n=n, seed=seed, dps=d["mean"], se=d["mean_std_dev"])


def metadata(g):
    v = g["gildra_applied_stats_v1"]
    if len(v) != 46:
        raise ValueError("Unexpected item layout")
    result = dict(id=g["id"], strength=v[0], ratings=v[27:31], armor=v[36] + v[37])
    if w := g.get("gildra_weapon"):
        result.update(
            weapon=[
                v[0],
                w["dps"],
                round(w["speedSeconds"] * 1000),
                (w["minDamage"] + w["maxDamage"]) / 2,
            ]
        )
    return result


def cache(sim):
    items = {}
    # Only the slot metadata enters the offline cache.
    for j, key in enumerate(BACK):
        gear = sample(
            sim,
            ROWS.index((0, key, NECK[j % len(NECK)], RING[j % len(RING)])),
            0,
            12345,
        )
        for slot, g in gear.items():
            label = str(g["id"]) if slot in SLOTS else slot
            row = metadata(g)
            if items.setdefault(label, row) != row:
                raise ValueError(label)
    if any(gear[k]["item_subclass"] != 4 for k in PLATE):
        raise ValueError("Expected plate")
    # Stat-only items have no DBC id. Preserve the underlying non-set slot
    # identities for membership checks, never their original procs.
    for line in PROFILE.read_text().splitlines():
        slot = line.partition("=")[0]
        if slot in ("wrists", "hands"):
            items[slot]["id"] = int(line.split(",id=")[1].split(",")[0])
    CACHE.write_text(
        json.dumps(dict(revision=REVISION, items=items), indent=2, allow_nan=False)
        + "\n"
    )


def encode(items, i):
    main, *accessories = ROWS[i]
    armor = [items[k] for k in PLATE] + [items[str(k)] for k in accessories]
    hands = [items["main_hand"], items["off_hand"]]
    if main:
        hands.reverse()
    ratings = [sum(a) for a in zip(*(g["ratings"] for g in armor + hands), strict=True)]
    return (
        " ".join(
            map(
                str,
                [
                    *ratings,
                    *hands[0]["weapon"],
                    *hands[1]["weapon"],
                    sum(g["strength"] for g in armor),
                    sum(g["armor"] for g in armor),
                    *(items[k]["id"] for k in PLATE),
                ],
            )
        )
        + "\n"
    )


def predict(keys):
    pack = json.loads(CACHE.read_text())
    if pack["revision"] != REVISION:
        raise ValueError("Mixed versions")
    lines = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "4",
            str(N),
            str(SEED),
            "--native",
            str(SECONDS),
            "--plate-stats",
            str(PROFILE),
        ],
        input="".join(encode(pack["items"], i) for i in keys),
        text=True,
    )
    return [
        dict(dps=float(dps), se=float(se), n=int(n), seed=SEED)
        for dps, se, n in map(str.split, lines.splitlines())
    ]


def run(sim):
    data = dict(rows=ROWS, seconds=SECONDS)
    for name, (seed, budgets) in RUNS.items():
        hybrid = name == "hybrid"
        data[name] = search(
            range(len(ROWS)),
            predict if hybrid else None,
            lambda i, n, s: sample(sim, i, n, s),
            seed=seed,
            budgets=budgets,
            reference_n=3000,
            workers=4,
            split=hybrid,
        )
        r = data[name]
        print(
            name,
            r["screen_seconds"],
            r["total_seconds"],
            r["final"]["shortlist"],
            r["final"]["remaining"],
            flush=True,
        )
    OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def report():
    data = json.loads(OUTPUT.read_text())
    if list(map(tuple, data["rows"])) != ROWS or data["seconds"] != SECONDS:
        raise ValueError("Grid")
    for name, (seed, budgets) in RUNS.items():
        r = data[name]
        hybrid = name == "hybrid"
        scores = {int(k): v for k, v in r["scores"].items()}
        if list(scores) != list(range(len(ROWS))) or any(
            (row["n"], row["seed"]) != ((N, SEED) if hybrid else (3000, seed + i))
            for i, row in scores.items()
        ):
            raise ValueError("Samples")
        if (
            sorted(scores, key=lambda i: -scores[i]["dps"])[:5]
            != r["final"]["shortlist"]
        ):
            raise ValueError("Shortlist")
        if hybrid and list(scores.values()) != predict(scores):
            raise ValueError("Replay")
        audit(r["final"], budgets, seed + len(ROWS), split=hybrid)
        r["scores"] = scores
    print(measure(data["hybrid"], data["full"], 0))
    for axis, slot in enumerate(("hands", *SLOTS)):
        print(
            slot, *slot_gains(data["hybrid"], data["full"], dict(enumerate(ROWS)), axis)
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cache")
    group.add_argument("--simc")
    args = parser.parse_args()
    if args.cache:
        cache(args.cache)
    elif args.simc:
        run(args.simc)
    else:
        report()
