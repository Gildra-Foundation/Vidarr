"""Independent exhaustive SimC oracle for the controlled mixed-slot experiment."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import resource
import sys
from time import perf_counter

from .ring_lots import ROOT, FIELDS
from .simc_live import simulate_report, check_report, MANIFEST

CASES = {
    "fury": (72, "Warrior_Fury", 570000000),
    "arms": (71, "Warrior_Arms", 580000000),
    "frost": (251, "Death_Knight_Frost", 590000000),
}
SLOTS = {
    "FEET": "feet",
    "WAIST": "waist",
    "TRINKET_1": "trinket1",
    "TRINKET_2": "trinket2",
    "MAIN_HAND": "main_hand",
    "OFF_HAND": "off_hand",
}
ITEMS = {
    268213: ("mazeroa_warlords_fury", "MAIN_HAND", "OFF_HAND"),
    268260: ("scaled_fiends_warboots", "FEET"),
    268259: ("girdle_of_toxic_regret", "WAIST"),
    270175: ("voracious_heart_of_ulatek", "TRINKET_1", "TRINKET_2"),
    270173: ("zuljins_guillotine_technique", "TRINKET_1", "TRINKET_2"),
}
WORKERS = 6


def baseline(spec):
    base = dict(
        feet="greaves_of_the_unformed,id=249381,bonus_id=12806/13335",
        waist="hatetied_waistchain,id=249380,bonus_id=12806/13335",
        trinket1="gaze_of_the_alnseer,id=249343,bonus_id=12806/13335",
        trinket2="heart_of_ancient_hunger,id=249342,bonus_id=12806/13335",
    )
    if spec != 251:
        base["main_hand"] = (
            "bellamys_final_judgement,id=249277,bonus_id=12806/13335,enchant_id=8041"
        )
    if spec == 72:
        base["off_hand"] = (
            "blood_knights_impetus,id=237847,bonus_id=8793/8960/12066/12693/13622/9627,enchant_id=7983"
        )
    return base


def plans(spec, market):
    # The fixture contains one variant per item. Each weapon and trinket
    # is unique-equipped. Inspect every physical receipt before deduplication.
    axes = {slot: [None] for slot in SLOTS}
    for lot in market["auctions"]:
        if "buyout" not in lot:
            continue
        for slot in ITEMS[lot["item"]["id"]][1:]:
            if slot != "OFF_HAND" or spec == 72:
                axes[slot].append(lot)
    (gem,) = market["regional"]["auctions"]
    best = {}
    for choices in product(*axes.values()):
        picked = {k: v for k, v in zip(axes, choices) if v}
        ids = [v["item"]["id"] for v in picked.values()]
        if len(set(ids)) != len(ids):
            continue
        for socket in range(1 + int("WAIST" in picked and gem["quantity"] > 0)):
            cost = (
                sum(v["buyout"] for v in picked.values()) + socket * gem["unit_price"]
            )
            if cost > market["budgetCopper"]:
                continue
            gear = baseline(spec)
            for slot, lot in picked.items():
                item = lot["item"]
                encoded = (
                    f'{ITEMS[item["id"]][0]},id={item["id"]},bonus_id='
                    + "/".join(map(str, item["bonus_lists"]))
                )
                gear[SLOTS[slot]] = encoded
            if socket:
                gear["waist"] += f',gem_id={gem["item"]["id"]}'
            if spec == 251 and "MAIN_HAND" in picked:
                gear["off_hand"] = "none"
            key = tuple(sorted(gear.items()))
            purchases = {k: v["id"] for k, v in picked.items()}
            if key not in best or cost < best[key]["cost"]:
                best[key] = dict(
                    purchases=purchases,
                    gem=socket * gem["item"]["id"],
                    cost=cost,
                    gear=gear,
                )
    return list(best.values())


def evaluate(binary, profile, spec, gear, n, seed):
    data = simulate_report(binary, profile, gear, n, seed)
    equipped = {k: v for k, v in gear.items() if v != "none"}
    score = check_report(data, spec, equipped, n, seed, 120)
    items = data["sim"]["players"][0]["gear"]
    if gear.get("off_hand") == "none" and "off_hand" in items:
        raise ValueError("Offhand retained")
    return score, items


def run(binary, profiles, name):
    spec, tag, seed = CASES[name]
    profile = profiles / f"MID2_{tag}.simc"
    raw = (ROOT / "mixed_lots.json").read_bytes()
    rows = plans(spec, json.loads(raw))
    result = dict(
        spec=spec,
        profile=profile.name,
        sha256=sha256(profile.read_bytes()).hexdigest(),
        market_sha256=sha256(raw).hexdigest(),
        build=MANIFEST["build"],
        revision=MANIFEST["revision"],
        workers=WORKERS,
        rows=rows,
    )

    yield from measure(binary, profile, result, seed, name, SLOTS, FIELDS)


def measure(binary, profile, result, seed, name, slots, fields):
    rows, spec = result["rows"], result["spec"]

    def sample(i):
        return evaluate(binary, profile, spec, rows[i]["gear"], n, seed + n * 1000 + i)

    catalog = {}
    for n, field in [(100, "screen"), (1500, "reference")]:
        start = perf_counter()
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for i, (score, items) in enumerate(pool.map(sample, range(len(rows)))):
                rows[i][field] = score
                if i == 0:
                    result["loadout"] = {
                        slot: {k: items[key][k] for k in fields}
                        for slot, key in slots.items()
                        if key in items
                    }
                for slot in rows[i]["purchases"]:
                    item = items[slots[slot]]
                    if (
                        item["unknown_bonus_count"]
                        or item["required_profession_id"]
                        or item["required_level"] > 90
                    ):
                        raise ValueError(item["encoded_item"])
                    if (
                        not rows[i].get("gem")
                        and ",gem_id=" not in item["encoded_item"]
                        and ",enchant_id=" not in item["encoded_item"]
                    ):
                        detail = {
                            k: item[k]
                            for k in FIELDS + ["set_id", "gildra_no_item_effects"]
                        }
                        if catalog.setdefault(str(item["id"]), detail) != detail:
                            raise ValueError("Inconsistent metadata")
        result[field + "_seconds"] = perf_counter() - start
        result["catalog"] = catalog
        result["max_child_rss_kib"] = resource.getrusage(
            resource.RUSAGE_CHILDREN
        ).ru_maxrss
        print(name, field, len(rows), result[field + "_seconds"], flush=True)
        yield result


if __name__ == "__main__":
    binary, profiles, out = map(lambda s: Path(s).resolve(), sys.argv[1:4])
    for name in sys.argv[4:] or CASES:
        for report in run(binary, profiles, name):
            (out / f"mixed_{name}.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n"
            )
