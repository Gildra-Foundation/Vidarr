"""Measure common-seed variance on actual Trueshot finalists, outside ranking."""

from concurrent.futures import ThreadPoolExecutor
import json
from math import isfinite, sqrt
from pathlib import Path
from statistics import correlation, variance, mean
import sys
from time import perf_counter

import marks_search as m

BUILD = "trueshot"
# The two unresolved leaders differ in haste. The control swaps crit and
# versatility without changing the action schedule of the leading build.
KEYS = (158, 152, 164)
SEED = 109000000
BLOCKS = 64
SIZE = 500
FILE = Path("sentinel_pairs.json")


def run(sim):
    grid = m.grid(BUILD)

    def job(args):
        seed, key = args
        level, *ratings = grid[key]
        return m.marks_batch.sample(sim, level, ratings, seed, SIZE, build=BUILD)

    start = perf_counter()
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(job, ((SEED + i, key) for i in range(BLOCKS) for key in KEYS))
        )
    return dict(seconds=perf_counter() - start, rows=rows, talents=m.BUILDS[BUILD])


def compare(a, b):
    if len(a) != len(b) or len(a) < 2:
        raise ValueError("Incomplete pairs")
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    unpaired = variance(a) + variance(b)
    return dict(
        difference=mean(diffs),
        correlation=correlation(a, b),
        paired_se=sqrt(variance(diffs) / len(a)),
        independent_se=sqrt(unpaired / len(a)),
        variance_ratio=variance(diffs) / unpaired,
    )


def report(data):
    grid = m.grid(BUILD)
    bows = json.loads(m.CACHE.read_text())
    rows = data["rows"]
    if (
        data["talents"] != m.BUILDS[BUILD]
        or len(rows) != BLOCKS * len(KEYS)
        or not 0 < data["seconds"] < float("inf")
    ):
        raise ValueError("Invalid run")
    samples = {k: [] for k in KEYS}
    for i, row in enumerate(rows):
        block, idx = divmod(i, len(KEYS))
        key = KEYS[idx]
        level, *ratings = grid[key]
        if list(row[:9]) != [
            level,
            *bows[str(level)],
            *ratings,
            SEED + block,
            SIZE,
        ] or not all(isfinite(x) and x > 0 for x in row[-2:]):
            raise ValueError("Unmatched job")
        samples[key].append(row[-2])
    return {k: compare(samples[KEYS[0]], samples[k]) for k in KEYS[1:]}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        data = run(sys.argv[1])
        report(data)
        FILE.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    data = json.loads(FILE.read_text())
    print(data["seconds"], report(data))
