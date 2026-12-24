"""Reproduce the two-pass model screen and independently verify its five picks."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter
from rage_search import BLEED_GRID, BERSERK_GRID, predict, simulate, TRIALS
from retail_search.audit import audit
from retail_search.final import verify
from retail_search.refine import shortlist

LIMITS = (500, 2000, 10000)


def screen(base, grid):
    start = perf_counter()
    keys = range(len(base.rows))
    scores = dict(zip(keys, predict(keys, grid=base), strict=True))
    first = perf_counter()
    top, refined = shortlist(scores, lambda ids: predict(ids, grid=grid, trials=4000))
    return dict(
        first_seconds=first - start,
        second_seconds=perf_counter() - first,
        scores=scores,
        refined=refined,
        top=top,
    )


def check(run, replay, base, grid, seed_base):
    scores = {int(k): v for k, v in run["scores"].items()}
    refined = {int(k): v for k, v in run["refined"].items()}
    if list(scores) != list(range(len(base.rows))):
        raise ValueError("Unexpected rows")
    for group, n, seed in [
        (scores, TRIALS, base.seed),
        (refined, 4000, grid.seed),
    ]:
        if any((v["n"], v["seed"]) != (n, seed) for v in group.values()):
            raise ValueError("Wrong model samples")
    top, second = shortlist(scores, lambda ids: [refined[i] for i in ids])
    if second != refined or top != run["top"] or top != run["final"]["shortlist"]:
        raise ValueError("Wrong shortlist")
    if replay:
        actual = screen(base, grid)
        if base is BERSERK_GRID and actual["scores"] != scores:
            from rounding_replay import PATH, report

            saved = json.loads(PATH.read_text())
            report(base, saved[base.path])
            scores = dict(enumerate(saved[base.path]))
            refined = {int(k): v for k, v in saved["refined"].items()}
            if actual["top"] != top:
                raise ValueError("New finalists require fresh verification")
        if actual["scores"] != scores or actual["refined"] != refined:
            raise ValueError("Rust scores changed")
    audit(run["final"], LIMITS, seed_base, split=True)
    full = json.loads(Path(base.path).read_text())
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
    parser.add_argument("--berserk", action="store_true")
    args = parser.parse_args()
    base = BERSERK_GRID if args.berserk else BLEED_GRID
    grid = replace(base, seed=5102401 if args.berserk else 4102401)
    seed_base = 10700000 if args.berserk else 9700000
    file = Path(base.path.replace("_search", "_refine"))
    if args.simc:
        result = screen(base, grid)
        print("selected", result["top"], "repeated", len(result["refined"]), flush=True)
        result["final"] = verify(
            result["top"],
            lambda i, n, s: simulate(args.simc, i, n, s, base),
            LIMITS,
            seed_base,
            split=True,
        )
        file.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    check(json.loads(file.read_text()), args.replay, base, grid, seed_base)
