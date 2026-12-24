"""Reproduce the two-pass model screen and independently verify its five picks."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter
from rage_search import BLEED_GRID, predict, simulate, TRIALS
from retail_search.audit import audit
from retail_search.final import verify
from retail_search.refine import shortlist

GRID = replace(BLEED_GRID, seed=4102401)
LIMITS = (500, 2000, 10000)
SEED = 9700000
FILE = Path("bleed_refine.json")


def screen():
    start = perf_counter()
    keys = range(len(GRID.rows))
    scores = dict(zip(keys, predict(keys, grid=BLEED_GRID), strict=True))
    first = perf_counter()
    top, refined = shortlist(scores, lambda ids: predict(ids, grid=GRID, trials=4000))
    return dict(
        first_seconds=first - start,
        second_seconds=perf_counter() - first,
        scores=scores,
        refined=refined,
        top=top,
    )


def check(run, replay):
    scores = {int(k): v for k, v in run["scores"].items()}
    refined = {int(k): v for k, v in run["refined"].items()}
    if list(scores) != list(range(len(GRID.rows))):
        raise ValueError("Unexpected rows")
    for group, n, seed in [
        (scores, TRIALS, BLEED_GRID.seed),
        (refined, 4000, GRID.seed),
    ]:
        if any((v["n"], v["seed"]) != (n, seed) for v in group.values()):
            raise ValueError("Wrong model samples")
    top, second = shortlist(scores, lambda ids: [refined[i] for i in ids])
    if second != refined or top != run["top"] or top != run["final"]["shortlist"]:
        raise ValueError("Wrong shortlist")
    if replay:
        actual = screen()
        if actual["scores"] != scores or actual["refined"] != refined:
            raise ValueError("Rust scores changed")
    audit(run["final"], LIMITS, SEED, split=True)
    full = json.loads(Path(BLEED_GRID.path).read_text())
    if full["hybrid"]["scores"] != run["scores"]:
        raise ValueError("First pass differs from baseline")
    times = [run[k] for k in ("first_seconds", "second_seconds")] + [
        run["final"]["seconds"]
    ]
    if not all(0 < t < float("inf") for t in times):
        raise ValueError("Invalid elapsed times")
    print(
        "rescored",
        len(refined),
        "top",
        top,
        "remaining",
        run["final"]["remaining"],
        "leader",
        run["final"]["winner"],
    )
    print(
        "seconds",
        times,
        "total",
        sum(times),
        "ratio",
        full["full"]["total_seconds"] / sum(times),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--simc")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    if args.simc:
        result = screen()
        print("selected", result["top"], "repeated", len(result["refined"]), flush=True)
        result["final"] = verify(
            result["top"],
            lambda i, n, s: simulate(args.simc, i, n, s, BLEED_GRID),
            LIMITS,
            SEED,
            split=True,
        )
        FILE.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    check(json.loads(FILE.read_text()), args.replay)
