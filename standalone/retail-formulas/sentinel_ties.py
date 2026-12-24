"""One independent comparison of the remaining Sentinel candidates."""

from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from time import perf_counter
import marks_search as search
from retail_search.final import Sample
from retail_search.quality import finalist_losses

N = 40000
SEEDS = {
    "critical": 79000000,
    "rapid": 85000000,
    "take_aim": 86000000,
    "lock": 100000000,
    "trueshot": 104000000,
    "tensile": 108000000,
    "calling": 113000000,
}


def confirm(sim, keys, build):
    grid = search.grid(build)
    bows = json.loads(search.CACHE.read_text())

    def sample(k):
        level, *ratings = grid[k]
        row = search.marks_batch.sample(
            sim, level, ratings, SEEDS[build] + k, N, build=build
        )
        if list(row[1:3]) != bows[str(level)]:
            raise ValueError("Stale bow")
        return row

    start = perf_counter()
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(keys, pool.map(sample, keys), strict=True))
    return dict(seconds=perf_counter() - start, rows=rows)


def report(keys, data, build):
    if list(map(int, data["rows"])) != keys or not 0 < data["seconds"] < float("inf"):
        raise ValueError("Unexpected finalists or time")
    grid = search.grid(build)
    bows = json.loads(search.CACHE.read_text())
    samples = {}
    for k in keys:
        row = data["rows"][str(k)]
        level, *ratings = grid[k]
        if row[:9] != [level, *bows[str(level)], *ratings, SEEDS[build] + k, N]:
            raise ValueError("Mismatched confirmation")
        samples[k] = Sample.from_simc(N, *row[-2:])
    print("seconds", data["seconds"])
    for k, bounds in finalist_losses(samples).items():
        print(k, samples[k], bounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim", nargs="?")
    parser.add_argument("--build", choices=SEEDS, default="critical")
    args = parser.parse_args()
    build = args.build
    output = search.path("ties", build)
    keys = sorted(
        set().union(
            *(search.replay(m, build)["final"]["remaining"] for m in search.SEEDS)
        )
    )
    if len(keys) < 2:
        raise ValueError("No tie")
    if args.sim:
        output.write_text(
            json.dumps(confirm(args.sim, keys, build), indent=2, allow_nan=False) + "\n"
        )
    report(keys, json.loads(output.read_text()), build)
