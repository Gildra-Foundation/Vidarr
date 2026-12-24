"""Arcane Mastery controls on fully socketed MID2 mail with no trinkets."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import marks_armor as m
from marks_armor import w, z

RANKS = (8041, 8040, 0)
GRID = [(i, r) for r in RANKS for i in range(len(w.BOWS))]
REFERENCE = Path("tests/marks_mid2_mastery.json")
SEED = 345000000


def sample(sim, cache, k, n, seed):
    i, r = GRID[k]
    return m.sample(sim, cache, i, n, seed, r)


def capture(sim):
    cache = m.load()
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                lambda k: sample(sim, cache, k, w.N, SEED + k), range(len(w.BOWS) * 2)
            )
        )
    REFERENCE.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")


OUTPUT = Path("tests/marks_mid2_mastery_search.json")
SEEDS = {"reference": 347000000, "model": 348000000}


def score(cache, keys, n, seed, sources=False):
    return m.score_gear(cache, [GRID[k] for k in keys], n, seed, sources)


def check_mastery(rows, controls, rank):
    for a, b in zip(rows, controls, strict=True):
        if (
            b["enchant"] != rank
            or not all(
                0 < x["mastery_uptime"] <= 100
                and 0 < x["mastery_grants"] < float("inf")
                for x in (a, b)
            )
            or abs(a["mastery_uptime"] - b["mastery_uptime"]) > 0.5
            or abs(a["mastery_grants"] - b["mastery_grants"]) > 0.1
        ):
            raise ValueError(("Wrong mastery proc", rank, b["id"]))


def compare(actual, reference):
    width = len(w.BOWS)
    if len(actual) != 2 * width or len(reference) != len(actual):
        raise ValueError("Incomplete enchant controls")
    result = []
    for i, rank in enumerate(RANKS[:2]):
        start = i * width
        rows = actual[start : start + width]
        controls = reference[start : start + width]
        check_mastery(rows, controls, rank)
        result.append(m.compare(rows, controls, SEED + start))
    return result


def search(
    sim, cache, grid=GRID, seeds=SEEDS, output=OUTPUT, measure=sample, evaluate=score
):
    data = dict(cache=cache, grid=grid)
    for method, seed in seeds.items():
        model = (
            (lambda keys: evaluate(cache, keys, z.TRIALS, seed - 1))
            if method == "model"
            else None
        )
        data[method] = z.search(
            range(len(grid)),
            model,
            lambda k, n, s: measure(sim, cache, k, n, s),
            seed=seed,
            budgets=z.BUDGETS,
            reference_n=3000,
            workers=4,
        )
    output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def replay(data, cache, grid=GRID, seeds=SEEDS, evaluate=score):
    if data["cache"] != cache or data["grid"] != json.loads(json.dumps(grid)):
        raise ValueError("Different armor or enchant grid")
    for k, row in data["reference"]["scores"].items():
        if row.get("enchant", 0) != grid[int(k)][1]:
            raise ValueError("Different enchant")
    return z.audit_search(
        data,
        range(len(grid)),
        seeds,
        lambda k: w.BOWS[grid[k][0]],
        lambda keys, n, s: evaluate(cache, keys, n, s),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    parser.add_argument("--sources", action="store_true")
    args = parser.parse_args()
    cache = m.load()
    if args.sources:
        if args.sim:
            capture(args.sim)
        scores = score(cache, range(2 * len(w.BOWS)), w.N, 346000000, True)
        print(compare(scores, json.loads(REFERENCE.read_text())))
        print("DPS", [round(x["dps"], 2) for x in scores])
    else:
        if args.sim:
            search(args.sim, cache)
        print(replay(json.loads(OUTPUT.read_text()), cache))
