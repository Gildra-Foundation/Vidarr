"""Common random numbers across independent five-way Sentinel comparisons."""

from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

import marks_search as m
from sentinel_pairs import compare

BASES = {
    "lock": (490, 720, 940, 250),
    "tensile": (710, 490, 950, 250),
    "calling": (560, 610, 1010, 220),
}
BLOCKS = 32
SIZE = 500
FILE = Path("sentinel_groups.json")


def experiments():
    for index, (build, base) in enumerate(BASES.items()):
        for axis in (0, 1):
            # Exchange the same amount of mastery for either crit or haste.
            variants = []
            for delta in (-64, -32, 0, 32, 64):
                row = list(base)
                row[axis] += delta
                row[2] -= delta
                variants.append(row)
            yield dict(
                build=build,
                talents=m.BUILDS[build],
                axis=axis,
                variants=variants,
                seed=114000000 + 1000 * index + 100 * axis,
            )


def run(sim, experiment):
    bows = json.loads(m.CACHE.read_text())

    def job(args):
        seed, ratings = args
        row = m.marks_batch.sample(
            sim, 295, ratings, seed, SIZE, build=experiment["build"]
        )
        if list(row[:9]) != [295, *bows["295"], *ratings, seed, SIZE]:
            raise ValueError("Mismatched simulation")
        return row[-2]

    start = perf_counter()
    with ThreadPoolExecutor(5) as pool:
        values = list(
            pool.map(
                job,
                (
                    (experiment["seed"] + i, r)
                    for i in range(BLOCKS)
                    for r in experiment["variants"]
                ),
            )
        )
    return dict(
        **experiment,
        seconds=perf_counter() - start,
        n=SIZE,
        blocks=[values[i : i + 5] for i in range(0, len(values), 5)]
    )


def report(data):
    for exp, row in zip(experiments(), data, strict=True):
        if (
            any(row[k] != v for k, v in exp.items())
            or row["n"] != SIZE
            or not 0 < row["seconds"] < float("inf")
        ):
            raise ValueError("Invalid group")
        blocks = row["blocks"]
        if len(blocks) != BLOCKS or any(
            len(b) != 5 or not all(isfinite(x) and x > 0 for x in b) for b in blocks
        ):
            raise ValueError("Incomplete block")
        samples = list(zip(*blocks, strict=True))
        ratios = [compare(a, b)["variance_ratio"] for a, b in combinations(samples, 2)]
        yield row["build"], ("crit", "haste")[row["axis"]], min(ratios), median(
            ratios
        ), max(ratios), sum(x < 1 for x in ratios), row["seconds"]


if __name__ == "__main__":
    if len(sys.argv) > 1:
        data = []
        for exp in experiments():
            data.append(run(sys.argv[1], exp))
            print(exp["build"], exp["axis"], flush=True)
        list(report(data))
        FILE.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    for result in report(json.loads(FILE.read_text())):
        print(*result)
