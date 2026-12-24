"""One independent comparison of the remaining Critical Precision candidates."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from time import perf_counter
import marks_search as search
from retail_search.final import Sample
from retail_search.quality import finalist_losses

BUILD = "critical"
N = 40000
SEED = 79000000
OUTPUT = Path("sentinel_critical_ties.json")


def confirm(sim, keys):
    grid = search.grid(BUILD)
    bows = json.loads(search.CACHE.read_text())

    def sample(k):
        level, *ratings = grid[k]
        row = search.marks_batch.sample(sim, level, ratings, SEED + k, N, build=BUILD)
        if list(row[1:3]) != bows[str(level)]:
            raise ValueError("Stale bow")
        return row

    start = perf_counter()
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(keys, pool.map(sample, keys), strict=True))
    return dict(seconds=perf_counter() - start, rows=rows)


def report(keys, data):
    if list(map(int, data["rows"])) != keys or not 0 < data["seconds"] < float("inf"):
        raise ValueError("Unexpected finalists or time")
    grid = search.grid(BUILD)
    bows = json.loads(search.CACHE.read_text())
    samples = {}
    for k in keys:
        row = data["rows"][str(k)]
        level, *ratings = grid[k]
        if row[:9] != [level, *bows[str(level)], *ratings, SEED + k, N]:
            raise ValueError("Mismatched confirmation")
        samples[k] = Sample.from_simc(N, *row[-2:])
    print("seconds", data["seconds"])
    for k, bounds in finalist_losses(samples).items():
        print(k, samples[k], bounds)


if __name__ == "__main__":
    keys = sorted(
        set().union(
            *(search.replay(m, BUILD)["final"]["remaining"] for m in search.SEEDS)
        )
    )
    if len(keys) < 2:
        raise ValueError("No tie")
    if len(sys.argv) > 1:
        OUTPUT.write_text(
            json.dumps(confirm(sys.argv[1], keys), indent=2, allow_nan=False) + "\n"
        )
    report(keys, json.loads(OUTPUT.read_text()))
