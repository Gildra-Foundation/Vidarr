"""Offline batch with real MID1 ring stats. SimC results enter only during audit."""

import csv
import json
from pathlib import Path
import subprocess
from plate_search import EQUIPPED, PROFILE, PLATE, encode_gear
from source import REVISION

RANKS = ((0, 0), (7967, 0), (7967, 7966), (7967, 7967))


# Encoded item suffixes distinguish the actual tested enchant/embellishment
# from other copies with the same base ID. Reject unknown effects.
KNOWN = {
    "wrists": (237834, 285, "bonus_id=8793/8960/12066/12384/13622/9627,gem_id=240900"),
    "hands": (151332, 289, "bonus_id=12806/13335"),
    "finger1": (193708, 289, "bonus_id=12806/13335,gem_id=240900,enchant_id=7967"),
    "finger2": (
        249920,
        289,
        "bonus_id=12806/13335,gem_id=240900/240900,enchant_id=7967",
    ),
}


def read_armor(rows, profile):
    slots = (*PLATE, "back", "neck", "finger1", "finger2")
    gear = {}
    for row in rows:
        slot = row["slot"]
        if row["profile"] != "MID1" or slot not in slots:
            continue
        if slot in gear or slot + "=" + row["encoded"] not in profile:
            raise ValueError(f"Stale or repeated {slot}")
        key, level = int(row["id"]), int(row["level"])
        if slot in PLATE and row["plate"] != "1":
            raise ValueError(slot)
        if slot in KNOWN:
            expected, ilevel, mods = KNOWN[slot]
            if (
                (key, level) != (expected, ilevel)
                or not row["encoded"].endswith(f",id={key},{mods}")
                or row["effects"] != "1"
            ):
                raise ValueError(f"Unexpected {slot} effect")
        elif row["effects"] != "0":
            raise ValueError(f"Unsupported {slot} effect")
        gear[slot] = dict(
            id=key,
            level=level,
            strength=float(row["strength"]),
            armor=float(row["armor"]) + float(row["bonus_armor"]),
            ratings=[
                float(row[k]) for k in ("crit", "haste", "mastery", "versatility")
            ],
        )
    if set(gear) != set(slots):
        raise ValueError("Incomplete armor")
    return gear


def lines():
    pack = json.loads(EQUIPPED.cache_path.read_text())
    if pack["revision"] != REVISION:
        raise ValueError("Cache revision")
    with Path("tests/equipped_items.csv").open() as f:
        gear = read_armor(csv.DictReader(f), PROFILE.read_text().splitlines())
    armor = list(gear.values())
    # Deliberately keep the unenchanted weapon control used by rings_reference.
    for slot, key in (("main_hand", 249277), ("off_hand", 251117)):
        gear[slot] = pack["items"][slot]
        if gear[slot]["id"] != key:
            raise ValueError("Weapon control drift")
    levels = [gear[s]["level"] for s in ("wrists", "hands")]
    return [encode_gear(gear, 0, armor, [*levels, *ranks]) for ranks in RANKS]


def predict(trials=10000):
    results = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "4",
            str(trials),
            "7700780",
            "--native",
            "150",
            "--gear-effects",
            str(PROFILE),
        ],
        input="".join(lines()),
        text=True,
    )
    scores = []
    for rank, row in zip(RANKS, results.splitlines(), strict=True):
        dps, se, n = row.split()
        if int(n) != trials or not float(dps) > 0 or not float(se) >= 0:
            raise ValueError(rank)
        scores.append(float(dps))
    if scores != sorted(set(scores)):
        raise ValueError("Unexpected enchant order")
    return scores


if __name__ == "__main__":
    scores = predict()
    with Path("tests/rings.csv").open() as f:
        refs = [r for r in csv.DictReader(f) if r["season"] == "1"]
    for rank, score, ref in zip(RANKS, scores, refs, strict=True):
        if (int(ref["first"]), int(ref["second"])) != rank:
            raise ValueError(rank)
        err = 100 * (score / float(ref["dps"]) - 1)
        print(rank, score, err)
        if abs(err) > 0.5:
            raise ValueError("DPS error")
