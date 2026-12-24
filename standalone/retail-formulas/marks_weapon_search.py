"""Offline screening of MID2 bows with mandatory SimC verification on both sides."""

import argparse
import json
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
        or set(cache["rest"]) != set(w.SLOTS)
        or tuple(x["id"] for x in cache["bows"]) != w.BOWS
    ):
        raise ValueError("Stale bow control")
    for item in cache["bows"]:
        if (
            item["driver"] != (1307906 if item["id"] == 268207 else 0)
            or not item["item"].endswith(",ilevel=344")
            or f',id={item["id"]},' not in item["item"]
            or (item["id"] == 268207 and ",bonus_id=13708," not in item["item"])
            or any(type(v) != int or v < 0 for v in w.totals(cache, item))
        ):
            raise ValueError("Unexpected weapon")
    return cache


def rust(cache, keys, n, seed, *, sources=False):
    lines = []
    for k in keys:
        b = cache["bows"][k]
        lines.append(
            " ".join(map(str, [b["driver"], b["weapon_sum"], *w.totals(cache, b)]))
        )
    output = subprocess.check_output(
        [
            "target/release/examples/marks_weapons",
            w.m.BUILDS["omnium"],
            w.m.RUNES,
            str(n),
            str(seed),
            *(["--sources"] if sources else []),
        ],
        input="\n".join(lines) + "\n",
        text=True,
    )
    records = []
    for line in output.splitlines():
        if sources:
            grants, uptime, *parts = map(float, line.split())
            records.append(
                dict(
                    grants=grants,
                    uptime=uptime,
                    dps=sum(parts),
                    sources=dict(zip(w.NAMES, parts, strict=True)),
                )
            )
        else:
            dps, se, count = line.split()
            if int(count) != n:
                raise ValueError("Unexpected model count")
            records.append(dict(seed=seed, n=n, dps=float(dps), se=float(se)))
    if len(records) != len(keys):
        raise ValueError("Missing candidate")
    return records


def run(sim, cache, method):
    seed = SEEDS[method]
    model = (
        (lambda keys: rust(cache, keys, TRIALS, seed - 1))
        if method == "model"
        else None
    )
    return search(
        range(len(w.BOWS)),
        model,
        lambda k, n, s: w.sample(sim, cache, k, n, s),
        seed=seed,
        budgets=BUDGETS,
        reference_n=3000,
        workers=4,
    )


def replay(data, cache):
    if data["cache"] != cache:
        raise ValueError("Different equipment")
    for method, seed in SEEDS.items():
        r = data[method]
        scores = {int(k): v for k, v in r["scores"].items()}
        if (
            r["method"] != method
            or list(scores) != list(range(len(w.BOWS)))
            or sorted(scores, key=lambda k: -scores[k]["dps"])[:5]
            != r["final"]["shortlist"]
            or not 0 < r["screen_seconds"] < r["total_seconds"]
            or r["total_seconds"] < r["screen_seconds"] + r["final"]["seconds"]
        ):
            raise ValueError("Invalid screen")
        if method == "reference":
            for k, row in scores.items():
                if (row["id"], row["seed"], row["n"]) != (w.BOWS[k], seed + k, 3000):
                    raise ValueError("Wrong reference sample")
        elif list(scores.values()) != rust(cache, list(scores), TRIALS, seed - 1):
            raise ValueError("Model changed")
        r["scores"] = scores
        audit(r["final"], BUDGETS, seed + len(scores))
        print(
            method,
            r["final"]["shortlist"],
            r["final"]["remaining"],
            r["screen_seconds"],
            r["total_seconds"],
        )
    return measure(data["model"], data["reference"], 0)


def compare(actual, reference):
    errors = []
    gains = []
    for i, (a, b, ident) in enumerate(zip(actual, reference, w.BOWS, strict=True)):
        if (b["id"], b["n"], b["seed"]) != (ident, w.N, w.SEED + i):
            raise ValueError("Wrong control")
        for row in (a, b):
            if (
                set(row["sources"]) != set(w.NAMES)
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
                for name in w.NAMES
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
    args = parser.parse_args()
    cache = load_cache()
    if args.sources:
        scores = rust(cache, range(len(w.BOWS)), w.N, 316000000, sources=True)
        print(compare(scores, json.loads(w.REFERENCE.read_text())))
        print("DPS", [round(x["dps"], 3) for x in scores])
        print("Venomcursed", scores[0]["grants"], scores[0]["uptime"])
    else:
        if args.sim:
            data = dict(cache=cache)
            for method in SEEDS:
                data[method] = run(args.sim, cache, method)
            OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        print(replay(json.loads(OUTPUT.read_text()), cache))
