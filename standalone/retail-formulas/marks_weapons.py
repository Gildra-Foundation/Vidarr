"""Static MID2 item extraction, independent bow controls and paired SimC finals."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile

import marks_batch as m
from marks_omnium import NAMES
from source import REVISION

BOWS = (268207, 249288, 270396, 270838, 272278, 263924, 259462, 250450)
SLOTS = "head neck shoulders back chest wrists hands waist legs feet finger1 finger2 trinket1 trinket2".split()
FIELDS = (
    "agility",
    "crit_rating",
    "haste_rating",
    "mastery_rating",
    "versatility_rating",
)
CACHE = Path("tests/marks_mid2_weapons.json")
REFERENCE = Path("tests/marks_mid2_reference.json")
N = 16000
SEED = 315000000
TIER = ("head", "shoulders", "chest", "hands", "legs")
STREAM = {0: 0, 2: 4000000, 5: 6000000}


NECK = "aqirbane_reliquary,id=268265,bonus_id=13668/13708,ilevel=344"


def control_offset(pieces, neck):
    if neck:
        if pieces != 5:
            raise ValueError("Neck control requires the full set")
        return 12000000
    return STREAM[pieces]


def tier_items(cache, pieces):
    if pieces not in STREAM:
        raise ValueError("Unsupported control")
    return {slot: cache["rest"][slot]["item"] for slot in TIER[:pieces]}


def venom_sources(cache, bow, pieces):
    chest = tier_items(cache, pieces).get("chest")
    if chest and not (
        ",id=271495," in chest and "bonus_id=13662/13708,ilevel=344," in chest
    ):
        raise ValueError("Unexpected breastplate effect")
    return int(bool(chest)) + int(bow["driver"] == 1307906)


def native(sim, gear, n, seed):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "report.json"
        subprocess.run(
            [
                sim,
                *[
                    x
                    for x in m.profile("omnium")
                    if not x.startswith(("main_hand=", "race="))
                ],
                "race=dwarf",
                "temporary_enchant=disabled",
                *gear,
                "max_time=120",
                f"iterations={n+1}",
                f"seed={seed}",
                f"json2={path}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        doc = json.loads(path.read_text())
    actor = doc["sim"]["players"][0]
    if (
        doc["git_revision"] != REVISION
        or actor["talents"] != m.BUILDS["radiant_edge"]
        or actor["race"] != "dwarf"
        or doc["sim"]["options"]["seed"] != seed
        or actor["collected_data"]["dps"]["count"] != n
    ):
        raise ValueError("Unexpected SimC control")
    return actor


def stats(item):
    if (
        item["gildra_metadata_version"] != 2
        or not item["redirected_stats_known"]
        or item["unknown_bonus_count"]
        or not item["content_tuning_known"]
    ):
        raise ValueError(item["encoded_item"])
    applied = item["gildra_applied_stats_v1"]
    values = [applied[i] for i in (1, 27, 28, 29, 30)]
    if not all(x.is_integer() and x >= 0 for x in values):
        raise ValueError(values)
    return list(map(int, values))


def weapon(item, enchant=0):
    if enchant not in (0, 8040, 8041):
        raise ValueError("Unsupported bow enchant")
    encoded = item["encoded_item"]
    if enchant:
        suffix = f",enchant_id={enchant}"
        if not encoded.endswith(suffix):
            raise ValueError("Unexpected bow enchant")
        encoded = encoded.removesuffix(suffix)
    bow = item["gildra_weapon"]
    venom = item["id"] == BOWS[0]
    if (
        item["ilevel"] != 344
        or item["item_class"] != 2
        or item["item_subclass"] != 2
        or bow["speedSeconds"] != 3
        or item["gildra_no_item_effects"] == (venom or bool(enchant))
        or "enchant_id=" in encoded
        or item["set_id"]
    ):
        raise ValueError(item["encoded_item"])
    return dict(
        item=encoded,
        id=item["id"],
        stats=stats(item),
        weapon_sum=int(bow["minDamage"] + bow["maxDamage"]),
        driver=1307906 if venom else 0,
    )


def extract(sim, profile):
    # The archive supplies item definitions only. Exclude gems, enchants and oil.
    rows = {
        line.split("=", 1)[0]: line
        for line in Path(profile).read_text().splitlines()
        if "=" in line
    }
    gear = [
        ",".join(
            x
            for x in rows[slot].split(",")
            if not x.startswith(("gem_id=", "enchant_id="))
        )
        for slot in [*SLOTS, "main_hand"]
    ]
    actor = native(sim, gear, 2, SEED - 100)
    items = actor["gear"]
    rest = {
        s: dict(item=items[s]["encoded_item"], stats=stats(items[s])) for s in SLOTS
    }
    bows = [weapon(items["main_hand"])]
    for i, ident in enumerate(BOWS[1:]):
        item = native(sim, [f"main_hand=,id={ident},ilevel=344"], 2, SEED - 90 + i)[
            "gear"
        ]["main_hand"]
        bows.append(weapon(item))
    if [b["id"] for b in bows] != list(BOWS):
        raise ValueError(bows)
    return dict(revision=REVISION, rest=rest, bows=bows)


def totals(cache, bow):
    return [
        sum(col)
        for col in zip(
            bow["stats"], *(x["stats"] for x in cache["rest"].values()), strict=True
        )
    ]


def sample(sim, cache, index, n, seed, pieces=0, neck=False):
    control_offset(pieces, neck)
    bow = cache["bows"][index]
    values = totals(cache, bow)
    tier = tier_items(cache, pieces)
    gear = [
        "main_hand=" + bow["item"],
        *(["neck=" + cache["rest"]["neck"]["item"]] if neck else []),
        *[f"{slot}={value}" for slot, value in tier.items()],
        *[f"gear_{key}={value}" for key, value in zip(FIELDS, values, strict=True)],
    ]
    p = native(sim, gear, n, seed)
    if any(
        p["gear"][slot]["set_id"] != 2059
        or p["gear"][slot]["encoded_item"] != item
        or p["gear"][slot]["gildra_no_item_effects"] != (slot != "chest")
        for slot, item in tier.items()
    ):
        raise ValueError("Unexpected tier item")
    if neck:
        item = p["gear"]["neck"]
        if (
            item["encoded_item"] != NECK
            or item["gildra_no_item_effects"]
            or stats(item) != cache["rest"]["neck"]["stats"]
            or any(x.get("spell") == 1317581 for x in p["buffs"])
        ):
            raise ValueError("Unexpected jewelry effect")
    if weapon(p["gear"]["main_hand"]) != bow:
        raise ValueError("Stale bow")
    return breakdown(p, bow, n, seed, venom_sources(cache, bow, pieces) > 0)


def breakdown(p, bow, n, seed, venom, names=NAMES):
    d = p["collected_data"]["dps"]
    parts = dict.fromkeys(names, 0.0)
    for s in p["stats"]:
        for action in (s, *s.get("children", [])):
            if "portion_aps" in action:
                parts[action["name"].removesuffix("_unload")] += action["portion_aps"][
                    "mean"
                ]
    if abs(sum(parts.values()) - d["mean"]) > 1e-6 or not all(parts.values()):
        raise ValueError(parts)
    buffs = [x for x in p["buffs"] if x.get("spell") == 1307910]
    if len(buffs) != int(venom):
        raise ValueError(("Unexpected Venomcursed effects", bow["id"], len(buffs)))
    return dict(
        id=bow["id"],
        seed=seed,
        n=n,
        dps=d["mean"],
        se=d["mean_std_dev"],
        sources=parts,
        uptime=buffs[0]["uptime"] if buffs else 0.0,
        grants=buffs[0]["start_count"] + buffs[0]["refresh_count"] if buffs else 0.0,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim")
    parser.add_argument("--extract")
    parser.add_argument("--pieces", type=int, choices=STREAM, default=0)
    parser.add_argument("--neck", action="store_true")
    args = parser.parse_args()
    if args.extract:
        result = extract(args.sim, args.extract)
    else:
        cache = json.loads(CACHE.read_text())
        with ThreadPoolExecutor(4) as pool:
            result = list(
                pool.map(
                    lambda i: sample(
                        args.sim,
                        cache,
                        i,
                        N,
                        SEED + control_offset(args.pieces, args.neck) + i,
                        args.pieces,
                        args.neck,
                    ),
                    range(len(BOWS)),
                )
            )
    print(json.dumps(result, indent=2, allow_nan=False))
