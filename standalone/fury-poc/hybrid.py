"""Measure full and hybrid gear searches serially with the same worker limit."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from functools import partial
import json
import subprocess
import sys
from offline import arguments, load, resolve
from sweep import grid, simulate

WORKERS = 6
K = 5
PROFILES = ("Elkardia", "MID1", "MID2")


def top(rows):
    return sorted(rows, key=lambda k: (-rows[k]["dps"], k))[:K]


def rust_score(candidate, binary, cache):
    i, name, data = candidate
    seed = 6200000 + i
    n = 400
    args = arguments(resolve(cache, data))
    result = (
        subprocess.check_output([binary, str(n), str(seed), *args], text=True)
        .splitlines()[-1]
        .split()
    )
    if result[0] != "DPS" or result[2] != "CI95":
        raise ValueError(name)
    return name, dict(dps=float(result[1]), se=float(result[3]) / 1.96, seed=seed, n=n)


def sim_score(candidate, binary, final):
    i, name, data = candidate
    seed = (6400000 if final else 6300000) + i
    return simulate(binary, name, data, seed, 2500 if final else 400)


def search(candidates, sim, rust=None):
    start = perf_counter()
    if rust:
        scorer = partial(
            rust_score, binary=rust, cache=load(Path("inputs/sweep-cache.json"))
        )
    else:
        scorer = partial(sim_score, binary=sim, final=False)
    with ThreadPoolExecutor(WORKERS) as pool:
        scores = dict(pool.map(scorer, candidates))
        shortlist = top(scores)
        by_name = {c[1]: c for c in candidates}
        selected = [by_name[k] for k in shortlist]
        split = perf_counter()
        final = dict(pool.map(partial(sim_score, binary=sim, final=True), selected))
        winner = top(final)[0]
    end = perf_counter()
    return dict(
        screen_seconds=split - start,
        final_seconds=end - split,
        total_seconds=end - start,
        shortlist=shortlist,
        winner=winner,
        scores=scores,
        final=final,
    )


if __name__ == "__main__":
    sim, rust = sys.argv[1:]
    all_gear = [(i, k, d) for i, (k, d) in enumerate(grid())]
    for j, name in enumerate(PROFILES):
        candidates = [c for c in all_gear if c[1].startswith(name + "-")]
        if len(set(c[1] for c in candidates)) != 117:
            raise ValueError(name)
        runs = {}
        order = ["hybrid", "full"]
        for mode in (order if j % 2 == 0 else reversed(order)):
            result = search(candidates, sim, rust if mode == "hybrid" else None)
            print(
                name,
                mode,
                result["total_seconds"],
                result["shortlist"],
                result["winner"],
                flush=True,
            )
            runs[mode] = result
        Path(f"hybrid_{name}.json").write_text(json.dumps(runs, indent=2) + "\n")
