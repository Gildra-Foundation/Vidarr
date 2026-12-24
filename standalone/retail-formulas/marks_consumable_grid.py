"""Full 48-candidate stock Sentinel gear search with a 400-trial screen."""

import json
from pathlib import Path
import marks_consumables as c
from marks_consumables import m, w, z

OUTPUT = Path("tests/marks_mid2_consumable_grid.json")
SEEDS = {"reference": 363000000, "model": 364000000}
N = 400


def score(cache, keys, n, seed):
    return m.score_gear(
        cache,
        [(k, 8041) for k in keys],
        n,
        seed,
        False,
        c.extras(4),
        c.h.EXTRA,
        c.OPTIONS["talents"],
    )


def sample(sim, cache, k, n, seed):
    i, pair = m.GRID[k]
    return dict(c.sample(sim, cache, i, n, seed, pair=pair), rings=list(pair))


def capture(sim, cache):
    data = dict(grid=m.GRID, cache=cache, effects=c.load())
    for method, seed in SEEDS.items():
        data[method] = z.search(
            range(len(m.GRID)),
            (
                None
                if method == "reference"
                else lambda keys: score(cache, keys, N, seed - 1)
            ),
            lambda k, n, s: sample(sim, cache, k, n, s),
            seed=seed,
            budgets=z.BUDGETS,
            reference_n=3000,
            workers=4,
        )
        print(
            method,
            data[method]["total_seconds"],
            data[method]["final"]["remaining"],
            flush=True,
        )
    OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def replay(data, cache, seeds=SEEDS, trials=N):
    if (
        data["cache"] != cache
        or data["effects"] != c.load()
        or data["grid"] != json.loads(json.dumps(m.GRID))
    ):
        raise ValueError("Unexpected consumable grid")
    for k, row in data["reference"]["scores"].items():
        i, pair = m.GRID[int(k)]
        if row["rings"] != list(pair) or row["trinkets"] != 2 or row["enchant"] != 8041:
            raise ValueError("Wrong gear")
        c.validate_stats(cache, row, i, 4)
    return z.audit_search(
        data,
        range(len(m.GRID)),
        seeds,
        lambda k: w.BOWS[m.GRID[k][0]],
        lambda keys, n, s: score(cache, keys, n, s),
        trials=trials,
    )


def individual(cache):
    from math import isclose

    keys = range(len(m.GRID))
    seed = SEEDS["model"] - 1
    grouped = score(cache, keys, N, seed)
    for j in range(len(m.RINGS)):
        block = range(j * c.WIDTH, (j + 1) * c.WIDTH)
        for k, r in zip(block, score(cache, block, N, seed), strict=True):
            for field in ("dps", "se"):
                if not isclose(grouped[k][field], r[field], rel_tol=1e-11):
                    raise ValueError(
                        (
                            "Ring interpolation drift",
                            k,
                            field,
                            grouped[k][field],
                            r[field],
                        )
                    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    parser.add_argument("--individual", action="store_true")
    args = parser.parse_args()
    cache = m.load()
    if args.sim:
        capture(args.sim, cache)
    if args.individual:
        individual(cache)
    print(replay(json.loads(OUTPUT.read_text()), cache))
