"""One independent comparison of unresolved Fury search finalists."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from math import comb, hypot
from pathlib import Path
from statistics import NormalDist
from time import perf_counter
from rage_search import (
    simulate,
    BASE_GRID,
    CHARGE_GRID,
    EXECUTE_GRID,
    STORM_GRID,
    DEMISE_GRID,
    NATIVE_GRID,
    FRENZY_GRID,
    BLEED_GRID,
    BERSERK_GRID,
    MID1_GRID,
)
from retail_search.final import Sample
from retail_search.quality import finalist_losses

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


def compare(ids, run, seed):
    if not 0 < run["seconds"] < float("inf") or len(run["scores"]) != len(ids):
        raise ValueError("Invalid run")
    samples = {}
    for i, score in zip(ids, run["scores"], strict=True):
        if (score["id"], score["seed"], score["n"]) != (
            i,
            seed + i,
            N,
        ):
            raise ValueError("Mismatched tie samples")
        samples[i] = Sample.from_simc(N, score["dps"], score["se"])
    losses = finalist_losses(samples)
    print("plausible leaders", [key for key, v in losses.items() if v.lower == 0])
    for key, bounds in losses.items():
        print(key, "DPS loss within finalists", bounds.lower, bounds.upper)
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demise", action="store_true")
    mode.add_argument("--berserk", action="store_true")
    mode.add_argument("--effects", action="store_true")
    mode.add_argument("--plate", action="store_true")
    mode.add_argument("--mid1", action="store_true")
    mode.add_argument("--bleeds", action="store_true")
    mode.add_argument("--frenzy", action="store_true")
    mode.add_argument("--native", action="store_true")
    mode.add_argument("--storm", action="store_true")
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--regression", action="store_true")
    parser.add_argument("simc", nargs="?")
    args = parser.parse_args()
    grid = EXECUTE_GRID if args.execute else CHARGE_GRID
    equipment = args.plate or args.effects
    if equipment:
        from plate_search import CONTROL, EQUIPPED, sample

        grid = EQUIPPED if args.effects else CONTROL
        data = json.loads(grid.output.read_text())
        if (
            list(map(tuple, data["rows"])) != grid.rows
            or data["seconds"] != grid.seconds
        ):
            raise ValueError("Unexpected grid")
        ids = sorted(
            set(data["hybrid"]["final"]["remaining"]).union(
                data["full"]["final"]["remaining"]
            )
        )
        path = Path("effect_ties.json" if args.effects else "plate_ties.json")
    elif args.mid1:
        grid = MID1_GRID
        ids = finalists(grid)
        path = Path("mid1_ties.json")
    elif args.berserk:
        grid = BERSERK_GRID
        refined = json.loads(Path("berserk_refine.json").read_text())
        ids = sorted(set(finalists(grid)).union(refined["final"]["remaining"]))
        path = Path("berserk_ties.json")
    elif args.bleeds:
        grid = BLEED_GRID
        ids = finalists(grid)
        path = Path("bleed_ties.json")
    elif args.native or args.frenzy:
        grid = FRENZY_GRID if args.frenzy else NATIVE_GRID
        ids = finalists(grid)
        path = Path("frenzy_ties.json" if args.frenzy else "native_ties.json")
    elif args.storm or args.demise:
        grid = DEMISE_GRID if args.demise else STORM_GRID
        ids = finalists(grid)
        path = Path("demise_ties.json" if args.demise else "storm_ties.json")
    elif args.regression:
        grid = BASE_GRID
        run = json.loads(Path("rage_regression.json").read_text())
        ids = sorted(run["final"]["remaining"])
        path = Path("rage_regression_ties.json")
    else:
        ids = finalists(grid)
        path = Path("execute_ties.json" if grid.execute else "charge_ties.json")
    seed = (11700000 if equipment else 8140000) + grid.offset
    if len(ids) < 2:
        raise SystemExit("No tie")
    if args.simc:

        def collect(i):
            if equipment:
                return dict(id=i, **sample(args.simc, i, N, seed + i, grid))
            return dict(id=i, **simulate(args.simc, i, N, seed + i, grid))

        start = perf_counter()
        with ThreadPoolExecutor(max_workers=5) as pool:
            scores = list(pool.map(collect, ids))
        run = dict(scores=scores, seconds=perf_counter() - start)
        compare(ids, run, seed)
        path.write_text(json.dumps(run, indent=2, allow_nan=False) + "\n")
    else:
        compare(ids, json.loads(path.read_text()), seed)
