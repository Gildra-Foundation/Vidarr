"""Measure the last SimC round on known close pairs at equal fight counts."""

import json
from pathlib import Path
from statistics import mean
import sys
from rage_search import BASE_GRID, CHARGE_GRID, EXECUTE_GRID, simulate
from retail_search.final import verify
from retail_search.audit import audit

PAIRS = (
    (BASE_GRID, [40, 41], 41),
    (CHARGE_GRID, [59, 65], 59),
    (EXECUTE_GRID, [83, 89], 83),
)
PATH = Path("split_pairs.json")
BUDGET = (8000,)


def seed(index, split):
    return 8710000 + 100 * index + 10 * int(split)


def measure(sim):
    results = []
    for i, (grid, keys, _) in enumerate(PAIRS):

        def collect(k, n, s):
            return simulate(sim, k, n, s, grid)

        row = {}
        for split in ([True, False] if i == 1 else [False, True]):
            row["split" if split else "single"] = verify(
                keys, collect, BUDGET, seed(i, split), split=split
            )
        results.append(row)
    return results


def report(results):
    for i, ((grid, keys, reference), row) in enumerate(
        zip(PAIRS, results, strict=True)
    ):
        for mode, split in [("single", False), ("split", True)]:
            run = row[mode]
            if run["shortlist"] != keys or run["fights"] != 2 * BUDGET[0]:
                raise ValueError("Inconsistent pair")
            audit(run, BUDGET, seed(i, split), split=split)
            print(
                grid.path,
                mode,
                round(run["seconds"], 3),
                run["winner"],
                "resolved",
                run["resolved"],
                "same direction",
                run["winner"] == reference,
            )
    times = [
        mean(row[mode]["seconds"] for row in results) for mode in ("single", "split")
    ]
    print("mean seconds", *times, "ratio", times[0] / times[1])


if __name__ == "__main__":
    if len(sys.argv) == 1:
        report(json.loads(PATH.read_text()))
    else:
        results = measure(sys.argv[1])
        report(results)
        PATH.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
