"""Offline screening of MID2 bows with mandatory SimC verification on both sides."""

import argparse
import json
import re
from math import isclose
from pathlib import Path
from statistics import mean
import subprocess
import sys
import marks_weapons as w

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.search import search
from retail_search.audit import audit
from retail_search.quality import measure

OUTPUT = Path("tests/marks_mid2_search.json")
BUDGETS = (500, 2000, 10000, 40000)
SEEDS = {"reference": 317000000, "model": 318000000}
TRIALS = 6000


def load_cache():
    cache = json.loads(w.CACHE.read_text())
    if (
        cache["revision"] != w.REVISION
        or cache["rest"]["neck"]["item"] != w.NECK
        or set(cache["rest"]) != set(w.SLOTS)
        or tuple(x["id"] for x in cache["bows"]) != w.BOWS
    ):
        raise ValueError("Stale bow control")
    for item in [*cache["rest"].values(), *cache["bows"]]:
        if len(item["stats"]) != len(w.FIELDS) or any(
            type(x) is not int or x < 0 for x in item["stats"]
        ):
            raise ValueError("Invalid cached stats")
    if tier_ids(cache, 5) != [271492, 271490, 271495, 271493, 271491]:
        raise ValueError("Wrong set items")
    w.venom_sources(cache, cache["bows"][0], 5)
    for item in cache["bows"]:
        bonus = "bonus_id=13708," if item["id"] == 268207 else ""
        if (
            item["driver"] != (1307906 if item["id"] == 268207 else 0)
            or not re.fullmatch(
                rf'[a-z0-9_]+,id={item["id"]},{bonus}ilevel=344', item["item"]
            )
            or type(item["weapon_sum"]) is not int
            or item["weapon_sum"] <= 0
        ):
            raise ValueError("Unexpected weapon")
    return cache


def tier_ids(cache, pieces):
    ids = []
    for item in w.tier_items(cache, pieces).values():
        match = re.fullmatch(
            r"[a-z0-9_]+,id=(\d+),bonus_id=[0-9/]+,ilevel=\d+,redirected_base_stats=\d+",
            item,
        )
        if not match:
            raise ValueError("Invalid tier item")
        ids.append(int(match[1]))
    if len(set(ids)) != pieces:
        raise ValueError("Duplicate tier item")
    return ids


def streams(pieces, neck=False, close=False):
    if close and not neck:
        raise ValueError("Close comparison requires the neck control")
    if neck:
        w.control_offset(pieces, neck)
        return {k: v + (14000000 if close else 12000000) for k, v in SEEDS.items()}
    offset = {0: 0, 2: 6000000, 5: 8000000}[pieces]
    return {k: v + offset for k, v in SEEDS.items()}


def rust(cache, keys, n, seed, *, sources=False, pieces=0, neck=False):
    w.control_offset(pieces, neck)
    lines = []
    for k in keys:
        b = cache["bows"][k]
        lines.append(
            " ".join(
                map(
                    str,
                    [
                        w.venom_sources(cache, b, pieces),
                        int(neck),
                        0,
                        0,
                        0,
                        0,
                        0,
                        0,
                        b["weapon_sum"],
                        *w.totals(cache, b),
                        *tier_ids(cache, pieces),
                    ],
                )
            )
        )
    return score_lines(lines, n, seed, sources)


def score_lines(lines, n, seed, sources, extras=(), talents=None):
    flags = {
        (): [],
        ("guillotine",): ["--guillotine"],
        ("guillotine", "devour_morsel"): ["--both"],
    }[extras]
    output = subprocess.check_output(
        [
            "target/release/examples/marks_weapons",
            talents or w.m.BUILDS["omnium"],
            w.m.RUNES,
            str(n),
            str(seed),
            *flags,
            *(["--sources"] if sources else []),
        ],
        input="\n".join(lines) + "\n",
        text=True,
    )
    records = []
    for line in output.splitlines():
        if sources:
            (
                grants,
                uptime,
                lining_grants,
                lining_uptime,
                mastery_grants,
                mastery_uptime,
                *parts,
            ) = map(float, line.split())
            info = {}
            if extras:
                blade, heart, time, stack, *parts = parts
                info["guillotine_count"] = blade
                if len(extras) > 1:
                    info.update(
                        devour_morsel_count=heart,
                        voracious_heart_of_ulatek_uptime=time,
                        devoured_strength_uptime=stack,
                    )
            records.append(
                dict(
                    **info,
                    grants=grants,
                    mastery_grants=mastery_grants,
                    mastery_uptime=mastery_uptime,
                    lining_grants=lining_grants,
                    lining_uptime=lining_uptime,
                    uptime=uptime,
                    dps=sum(parts),
                    sources=dict(zip(w.NAMES + extras, parts, strict=True)),
                )
            )
        else:
            dps, se, count = line.split()
            if int(count) != n:
                raise ValueError("Unexpected model count")
            records.append(dict(seed=seed, n=n, dps=float(dps), se=float(se)))
    if len(records) != len(lines):
        raise ValueError("Missing candidate")
    return records


def run(sim, cache, method, pieces, neck=False, close=False):
    seed = streams(pieces, neck, close)[method]
    model = (
        (lambda keys: rust(cache, keys, TRIALS, seed - 1, pieces=pieces, neck=neck))
        if method == "model"
        else None
    )
    return search(
        range(int(close), len(w.BOWS)),
        model,
        lambda k, n, s: w.sample(sim, cache, k, n, s, pieces, neck),
        seed=seed,
        budgets=BUDGETS,
        reference_n=3000,
        workers=4,
    )


def replay(data, cache, pieces=0, neck=False, close=False):
    data = data.copy()
    if (
        data.get("neck", False) is not neck
        or data.get("close", False) is not close
        or data["cache"] != cache
        or data.get("pieces", 0) != pieces
    ):
        raise ValueError("Different equipment")
    keys = range(int(close), len(w.BOWS))
    return audit_search(
        data,
        keys,
        streams(pieces, neck, close),
        lambda k: w.BOWS[k],
        lambda keys, n, seed: rust(cache, keys, n, seed, pieces=pieces, neck=neck),
    )


def audit_search(data, keys, seeds, identifier, score, trials=TRIALS):
    data = data.copy()
    for method, seed in seeds.items():
        r = data[method]
        if list(r["scores"]) != list(map(str, keys)):
            raise ValueError("Invalid candidate order")
        scores = {int(k): v for k, v in r["scores"].items()}
        if (
            r["method"] != method
            or any(
                not 0 < row["dps"] < float("inf") or not 0 <= row["se"] < float("inf")
                for row in scores.values()
            )
            or sorted(scores, key=lambda k: -scores[k]["dps"])[:5]
            != r["final"]["shortlist"]
            or not 0 < r["screen_seconds"] < r["total_seconds"]
            or r["total_seconds"] < r["screen_seconds"] + r["final"]["seconds"]
        ):
            raise ValueError("Invalid screen")
        if method == "reference":
            for k, row in scores.items():
                if (row["id"], row["seed"], row["n"]) != (
                    identifier(k),
                    seed + keys.index(k),
                    3000,
                ):
                    raise ValueError("Wrong reference sample")
        elif list(scores.values()) != score(list(scores), trials, seed - 1):
            raise ValueError("Model changed")
        data[method] = dict(r, scores=scores)
        audit(r["final"], BUDGETS, seed + len(scores))
        print(
            method,
            r["final"]["shortlist"],
            r["final"]["remaining"],
            r["screen_seconds"],
            r["total_seconds"],
        )
    return measure(data["model"], data["reference"], keys[0])


def compare(actual, reference, pieces=0, neck=False):
    return compare_controls(actual, reference, w.SEED + w.control_offset(pieces, neck))


def compare_controls(actual, reference, seed, names=w.NAMES, trials=w.N, ids=w.BOWS):
    errors = []
    gains = []
    for i, (a, b, ident) in enumerate(zip(actual, reference, ids, strict=True)):
        if (b["id"], b["n"], b["seed"]) != (
            ident,
            trials,
            seed + i,
        ):
            raise ValueError("Wrong control")
        for row in (a, b):
            if (
                set(row["sources"]) != set(names)
                or not all(0 < x < float("inf") for x in row["sources"].values())
                or not isclose(sum(row["sources"].values()), row["dps"], abs_tol=1e-6)
                or not 0 <= row["uptime"] <= 100
                or not 0 <= row["grants"] < float("inf")
            ):
                raise ValueError("Invalid damage breakdown")
        if (
            abs(a["uptime"] - b["uptime"]) > 0.5
            or abs(a["grants"] - b["grants"]) > 0.1
            or any(
                abs(a["sources"][name] - b["sources"][name]) > 0.0015 * b["dps"]
                for name in names
            )
        ):
            raise ValueError(("Effect or damage source changed", ident))
        errors.append(abs(100 * (a["dps"] / b["dps"] - 1)))
        if i:
            gains.append(
                abs(
                    100 * (a["dps"] / actual[0]["dps"] - b["dps"] / reference[0]["dps"])
                )
            )
    if max(errors) > 0.5 or mean(gains) > 0.2:
        raise ValueError((errors, gains))
    return max(errors), mean(gains), max(gains)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    parser.add_argument("--sources", action="store_true")
    parser.add_argument("--pieces", type=int, choices=w.STREAM, default=0)
    parser.add_argument("--neck", action="store_true")
    parser.add_argument(
        "--close", action="store_true", help="Exclude bow 268207 in both searches"
    )
    args = parser.parse_args()
    neck, close = args.neck, args.close
    if close and (args.sources or not neck):
        parser.error("--close is for hybrid searches with --neck")
    pieces = args.pieces
    cache = load_cache()
    ref = Path(f"tests/marks_mid2_tier{pieces}.json") if pieces else w.REFERENCE
    output = Path(f"tests/marks_mid2_search{pieces}.json") if pieces else OUTPUT
    if neck:
        ref = Path("tests/marks_mid2_neck.json")
        output = Path(
            "tests/marks_mid2_close_search.json"
            if close
            else "tests/marks_mid2_neck_search.json"
        )
    if args.sources:
        scores = rust(
            cache,
            range(len(w.BOWS)),
            w.N,
            316000000 + w.control_offset(pieces, neck),
            sources=True,
            pieces=pieces,
            neck=neck,
        )
        print(compare(scores, json.loads(ref.read_text()), pieces, neck))
        print("DPS", [round(x["dps"], 3) for x in scores])
        print("Venomcursed", scores[0]["grants"], scores[0]["uptime"])
    else:
        if args.sim:
            data = dict(cache=cache, pieces=pieces)
            if neck:
                data.update(neck=neck, close=close)
            for method in SEEDS:
                data[method] = run(args.sim, cache, method, pieces, neck, close)
            output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        print(replay(json.loads(output.read_text()), cache, pieces, neck, close))
