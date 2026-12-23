"""One independent comparison of unresolved Fury search finalists."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from math import comb, hypot
from pathlib import Path
from statistics import NormalDist
from time import perf_counter
from rage_search import simulate, CHARGE_GRID, EXECUTE_GRID
from retail_search.final import Sample

N = 40000


def finalists(grid):
    d = json.loads(Path(grid.path).read_text())
    return sorted(
        set().union(
            *(
                f["remaining"]
                for f in [d["hybrid"]["final"], d["full"]["final"], d["fixed"]]
            )
        )
    )


def compare(ids, run, grid):
    if not 0 < run["seconds"] < float("inf") or len(run["scores"]) != len(ids):
        raise ValueError("Invalid run")
    samples = {}
    for i, score in zip(ids, run["scores"], strict=True):
        if (score["id"], score["seed"], score["n"]) != (
            i,
            8140000 + grid.offset + i,
            N,
        ):
            raise ValueError("Mismatched tie samples")
        samples[i] = Sample.from_simc(N, score["dps"], score["se"])
    z = NormalDist().inv_cdf(1 - 0.01 / (2 * comb(len(ids), 2)))
    print("seconds", run["seconds"])
    for a, b in combinations(ids, 2):
        x, y = samples[a], samples[b]
        diff = x.dps - y.dps
        margin = z * hypot(x.se, y.se)
        print(
            a,
            b,
            "DPS",
            x.dps,
            y.dps,
            "difference",
            diff,
            "interval",
            diff - margin,
            diff + margin,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("simc", nargs="?")
    args = parser.parse_args()
    grid = EXECUTE_GRID if args.execute else CHARGE_GRID
    ids = finalists(grid)
    if len(ids) < 2:
        raise SystemExit("No tie")
    path = Path("execute_ties.json" if grid.execute else "charge_ties.json")
    if args.simc:

        def collect(i):
            return dict(
                id=i, **simulate(args.simc, i, N, 8140000 + grid.offset + i, grid)
            )

        start = perf_counter()
        with ThreadPoolExecutor(max_workers=5) as pool:
            scores = list(pool.map(collect, ids))
        run = dict(scores=scores, seconds=perf_counter() - start)
        compare(ids, run, grid)
        path.write_text(json.dumps(run, indent=2, allow_nan=False) + "\n")
    else:
        compare(ids, json.loads(path.read_text()), grid)
