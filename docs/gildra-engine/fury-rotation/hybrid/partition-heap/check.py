"""Recompute the live solver reserve and verify all observer counters."""

import csv
from itertools import product
from pathlib import Path
import re
import sys


def require(test, label):
    if not test:
        raise ValueError(label)


def read(file):
    with file.open() as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 24, "row count")
    result = {}
    for row in rows:
        key = tuple(row[k] for k in ["actor", "inputs", "workers", "groups"])
        require(key not in result, key)
        result[key] = row
        require(
            [int(row[k]) for k in ("lists", "candidates", "rows", "contrasts")]
            == [32, 33, 192, 352],
            key,
        )
        if row["inputs"] == "tied":
            require(row["positive_se"] == "0" and row["ratios"] == "192", key)
        else:
            require(
                0 < int(row["positive_se"]) <= 160 and 128 < int(row["ratios"]) <= 192,
                key,
            )
        require(0 < int(row["live_bytes"]) <= int(row["peak_bytes"]) <= 32 * 2**20, key)
        require(re.fullmatch(r"[a-f0-9]{64}", row["sha256"]), key)
    return result


def verify(data):
    for actor, mode, g in product(
        ["Elkardia", "Mid1", "Mid2"], ["varied", "tied"], ["32", "256"]
    ):
        one, two = (data[(actor, mode, n, g)] for n in ("1", "2"))
        for k in ("sha256", "ratios", "positive_se"):
            require(one[k] == two[k], (actor, mode, g, k))
        print(
            actor,
            mode,
            g,
            "peak_MiB",
            *[f"{int(row['peak_bytes'])/2**20:.3f}" for row in (one, two)],
        )
    peak = max(int(r["peak_bytes"]) for r in data.values())
    print("peak_bytes", peak, "headroom_bytes", 32 * 2**20 - peak)


if __name__ == "__main__":
    recorded = read(Path(__file__).with_name("allocations.csv"))
    verify(recorded)
    if len(sys.argv) > 1:
        current = read(Path(sys.argv[1]))
        verify(current)
        for key, row in recorded.items():
            for field in ("sha256", "ratios", "positive_se"):
                require(current[key][field] == row[field], (key, field))
