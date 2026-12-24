"""MID2 Hunter armor, socket bonuses, ring enchants and Arcanoweave."""

import argparse
import json
from itertools import combinations_with_replacement
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import marks_weapon_search as z
from marks_weapon_search import w

MAIL = {"head", "shoulders", "chest", "waist", "legs", "feet", "wrists", "hands"}
PROFILE = Path("tests/marks_mid2_armor.simc")
CACHE = PROFILE.with_suffix(".json")
REFERENCE = Path("tests/marks_mid2_armor_reference.json")
SEED = 335000000
SEEDS = {"reference": 337000000, "model": 338000000}
OUTPUT = Path("tests/marks_mid2_armor_search.json")
DIRECT = Path("tests/marks_mid2_armor_direct.json")
RINGS = list(combinations_with_replacement([7967, 7966, 0], 2))
GRID = [(k, pair) for pair in RINGS for k in range(len(w.BOWS))]


def rows():
    lines = PROFILE.read_text().splitlines()
    result = dict(line.split("=", 1) for line in lines)
    if len(result) != len(lines) or set(result) != set(w.SLOTS[:-2]):
        raise ValueError("Missing or repeated armor slot")
    return result


def gear_for(pair):
    armor = rows()
    if pair not in RINGS:
        raise ValueError("Unknown ring enchants")
    for slot, e in zip(("finger1", "finger2"), pair, strict=True):
        if not armor[slot].endswith(",enchant_id=7967"):
            raise ValueError("Different base enchant")
        armor[slot] = armor[slot].removesuffix(",enchant_id=7967") + (
            f",enchant_id={e}" if e else ""
        )
    return armor


def actor(sim, bow, n, seed, pair=RINGS[0], enchant=0, extras=None):
    armor = gear_for(pair)
    if extras:
        armor.update({k: v["item"] for k, v in extras.items()})
    weapon = bow["item"] + (f",enchant_id={enchant}" if enchant else "")
    a = w.native(
        sim,
        [*(f"{k}={v}" for k, v in armor.items()), "main_hand=" + weapon],
        n,
        seed,
    )
    gear = a["gear"]
    effects = {"head", "neck", "chest", "waist", "wrists", "finger1", "finger2"}
    if extras:
        effects.update(extras)
    # 268249 retains native spell 1305830 even with no ring enchant.
    if not pair[0]:
        effects.remove("finger1")
    if (
        set(gear) != set(armor) | {"main_hand"}
        or w.weapon(gear["main_hand"], enchant) != bow
    ):
        raise ValueError("Unexpected weapon or slot")
    for slot, item in armor.items():
        g = gear[slot]
        if (
            g["encoded_item"] != item
            or (slot in MAIL and (g["item_class"], g["item_subclass"]) != (4, 3))
            or g["gildra_no_item_effects"] == (slot in effects)
            or g["set_id"]
            != (2059 if slot in w.TIER else 2070 if slot == "trinket2" else 0)
        ):
            raise ValueError((slot, g["encoded_item"], g["set_id"]))
    return a


def extract(a):
    return dict(
        revision=w.REVISION,
        rest={
            k: dict(item=g["encoded_item"], stats=w.stats(g))
            for k, g in a["gear"].items()
            if k != "main_hand"
        },
    )


def sample(sim, cache, k, n, seed, enchant=0, extras=None, names=w.NAMES):
    index, pair = GRID[k]
    bow = cache["bows"][index]
    a = actor(sim, bow, n, seed, pair, enchant, extras)
    return summarize(a, cache, bow, n, seed, enchant, extras, names)


def summarize(a, cache, bow, n, seed, enchant, extras, names):
    expected = {**cache["rest"], **(extras or {})}
    if any(
        row["stats"] != expected[slot]["stats"]
        for slot, row in extract(a)["rest"].items()
    ):
        raise ValueError("Changed static armor")
    d = w.breakdown(a, bow, n, seed, True, names)
    if extras:
        for s in a["stats"]:
            if s["name"] in ("guillotine", "devour_morsel"):
                d[s["name"] + "_count"] = s["num_executes"]["mean"]
        for buff in a["buffs"]:
            if buff.get("spell") in (1297761, 1305376):
                d[buff["name"] + "_uptime"] = buff["uptime"]
    insight = [b for b in a["buffs"] if b.get("spell") == 1241759]
    if len(insight) != int(bool(enchant)):
        raise ValueError("Unexpected Genius Insight")
    if enchant:
        buff = insight[0]
        d.update(
            enchant=enchant,
            mastery_grants=buff["start_count"] + buff["refresh_count"],
            mastery_uptime=buff["uptime"],
        )
    (lining,) = [b for b in a["buffs"] if b.get("spell") == 1229746]
    return dict(
        **d,
        lining_uptime=lining["uptime"],
        lining_grants=lining["start_count"] + lining["refresh_count"],
    )


def load():
    cache = json.loads(CACHE.read_text())
    if (
        cache["revision"] != w.REVISION
        or {k: v["item"] for k, v in cache["rest"].items()} != rows()
    ):
        raise ValueError("Stale armor")
    base = z.load_cache()
    for slot, row in cache["rest"].items():
        item = ",".join(
            x
            for x in row["item"].split(",")
            if not x.startswith(("gem_id=", "enchant_id="))
        )
        if (
            item != base["rest"][slot]["item"]
            or len(row["stats"]) != len(w.FIELDS)
            or any(type(x) is not int or x < 0 for x in row["stats"])
        ):
            raise ValueError("Wrong base armor")
    return dict(**cache, bows=base["bows"])


def capture(sim):
    base = z.load_cache()
    a = actor(sim, base["bows"][0], 2, SEED - 100)
    CACHE.write_text(json.dumps(extract(a), indent=2) + "\n")
    cache = load()
    with ThreadPoolExecutor(4) as pool:
        controls = list(
            pool.map(lambda i: sample(sim, cache, i, w.N, SEED + i), range(len(w.BOWS)))
        )
    REFERENCE.write_text(json.dumps(controls, indent=2, allow_nan=False) + "\n")


def rust(cache, keys, n, seed, sources=False):
    return score_gear(cache, [(i, 0) for i in keys], n, seed, sources)


def score_gear(
    cache, variants, n, seed, sources=False, extras=None, names=(), talents=None
):
    lines = []
    tier, colors, linings = effects(cache)
    if extras:
        cache = dict(cache, rest={**cache["rest"], **extras})
    for k, enchant in variants:
        index, pair = GRID[k]
        b = cache["bows"][index]
        values = [
            1 + int(b["driver"] == 1307906),
            1,
            1,
            *pair,
            colors,
            linings,
            enchant,
            b["weapon_sum"],
            *w.totals(cache, b),
            *tier,
        ]
        lines.append(" ".join(map(str, values)))
    return z.score_lines(lines, n, seed, sources, names, talents)


def effects(cache):
    # The cache is restricted to the archived mail set, including crafted slots.
    items = {
        k: dict(p.split("=", 1) for p in row["item"].split(",")[1:])
        for k, row in cache["rest"].items()
    }
    if set(items) != set(w.SLOTS[:-2]):
        raise ValueError("Incomplete armor")
    for slot in ("chest", "neck"):
        if items[slot]["ilevel"] != "344" or "13708" not in items[slot][
            "bonus_id"
        ].split("/"):
            raise ValueError("Wrong Venomcursed driver")
    enchants = {
        slot: item["enchant_id"] for slot, item in items.items() if "enchant_id" in item
    }
    if enchants != {
        "head": "7961",
        "chest": "7987",
        "legs": "8159",
        "finger1": "7967",
        "finger2": "7967",
    }:
        raise ValueError("Unsupported base enchants")
    tier = [int(items[s]["id"]) for s in w.TIER]
    gems = {
        int(x)
        for item in items.values()
        if "gem_id" in item
        for x in item["gem_id"].split("/")
    }
    if (
        gems != {240967, 240914, 240898, 240890, 240908}
        or items["head"]["gem_id"] != "240967"
    ):
        raise ValueError("Unknown diamond or gem color")
    for slot in ("wrists", "waist"):
        # Bonus list 12384 -> item effect 208649 -> spell 1283697.
        if items[slot]["ilevel"] != "331" or "12384" not in items[slot][
            "bonus_id"
        ].split("/"):
            raise ValueError("Unexpected lining")
    return tier, len(gems - {240967}), 2


def compare(actual, reference, seed=SEED, names=w.NAMES, trials=w.N, ids=w.BOWS):
    result = z.compare_controls(actual, reference, seed, names, trials, ids)
    for a, b in zip(actual, reference, strict=True):
        if (
            not all(
                0 < x["lining_uptime"] <= 100 and 0 < x["lining_grants"] < float("inf")
                for x in (a, b)
            )
            or abs(a["lining_uptime"] - b["lining_uptime"]) > 0.5
            or abs(a["lining_grants"] - b["lining_grants"]) > 0.1
        ):
            raise ValueError(
                (
                    "Changed Arcanoweave proc",
                    b["id"],
                    a["lining_uptime"] - b["lining_uptime"],
                    a["lining_grants"] - b["lining_grants"],
                )
            )
    return result


def hybrid(sim, cache, reference=None):
    data = dict(cache=cache, grid=GRID)
    if reference is not None:
        data["reference"] = reference
    for method, seed in SEEDS.items():
        if method in data:
            continue
        score = (
            (lambda keys: rust(cache, keys, z.TRIALS, seed - 1))
            if method == "model"
            else None
        )
        data[method] = z.search(
            range(len(GRID)),
            score,
            lambda k, n, s: sample(sim, cache, k, n, s),
            seed=seed,
            budgets=z.BUDGETS,
            reference_n=3000,
            workers=4,
        )
    OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def reuse_check(data, direct):
    if (
        data["grid"] != direct["grid"]
        or data["cache"] != direct["cache"]
        or data["reference"] != direct["reference"]
    ):
        raise ValueError("Incompatible reference")
    a, b = data["model"], direct["model"]
    if (
        not 0 < b["screen_seconds"] < b["total_seconds"] < float("inf")
        or b["total_seconds"] < b["screen_seconds"] + b["final"]["seconds"]
    ):
        raise ValueError("Invalid direct timing")
    if (
        a["final"]["shortlist"] != b["final"]["shortlist"]
        or a["scores"].keys() != b["scores"].keys()
    ):
        raise ValueError("Different shortlist")
    errors = []
    for k, row in a["scores"].items():
        old = b["scores"][k]
        if (row["seed"], row["n"]) != (old["seed"], old["n"]):
            raise ValueError("Unpaired scores")
        for field in ("dps", "se"):
            if not 0 < old[field] < float("inf") or not 0 < row[field] < float("inf"):
                raise ValueError("Invalid statistic")
            errors.append(abs(row[field] / old[field] - 1))
    if max(errors) > 1e-10:
        raise ValueError("Ring interpolation mismatch")
    z.audit(b["final"], z.BUDGETS, SEEDS["model"] + len(GRID))
    return max(errors), b["screen_seconds"] / a["screen_seconds"]


def replay(data, cache):
    if data["cache"] != cache or data["grid"] != json.loads(json.dumps(GRID)):
        raise ValueError("Changed armor or comparison grid")
    return z.audit_search(
        data,
        range(len(GRID)),
        SEEDS,
        lambda k: w.BOWS[GRID[k][0]],
        lambda keys, n, s: rust(cache, keys, n, s),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    parser.add_argument("--sources", action="store_true")
    parser.add_argument("--reuse-check", action="store_true")
    args = parser.parse_args()
    if args.reuse_check and args.sources:
        parser.error("Choose either --sources or --reuse-check")
    if args.sources:
        if args.sim:
            capture(args.sim)
        scores = rust(load(), range(len(w.BOWS)), w.N, SEED + 1000000, True)
        print(compare(scores, json.loads(REFERENCE.read_text())))
        print("DPS", [round(x["dps"], 2) for x in scores])
    else:
        cache = load()
        if args.sim:
            reference = (
                json.loads(DIRECT.read_text())["reference"]
                if args.reuse_check
                else None
            )
            hybrid(args.sim, cache, reference)
        if args.reuse_check:
            print(
                "Max relative error, screen speedup",
                reuse_check(
                    json.loads(OUTPUT.read_text()), json.loads(DIRECT.read_text())
                ),
            )
        print(replay(json.loads(OUTPUT.read_text()), cache))
