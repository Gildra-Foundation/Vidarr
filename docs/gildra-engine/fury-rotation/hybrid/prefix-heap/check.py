"""Independently verify the full grid, accounting, bit digests and resource limits."""

import csv
from itertools import product
from pathlib import Path
import re
from statistics import median
import sys

INPUT = Path(__file__).with_name("allocations.csv")
METHODS = ("shared", "split")
SHAPES = ("alternating", "halves")
ACTORS = ("Elkardia", "MID1", "MID2")
MAX_HEAP = 32 * 2**20
KEYS = "actor inputs shape workers trial method".split()
VALUES = (
    "pilot short long short_models long_models union prepared vector_groups "
    "ratios contrasts positive_se pilot_peak pilot_live peak_bytes live_bytes rss_kib cpu_ns wall_ns"
).split()
HASHES = ("pilot_sha256", "ranking_sha256")


def require(ok, label):
    if not ok:
        raise ValueError(label)


def read(path):
    with path.open(newline="") as f:
        reader = csv.DictReader(f, strict=True)
        require(reader.fieldnames == [*KEYS, *VALUES, *HASHES], "header")
        return list(reader)


def verify(rows, reference=None):
    data = {}
    seen = {}
    pending = set(
        product(
            ACTORS,
            ("varied", "tied"),
            SHAPES,
            (("1", "1"), ("2", "1"), ("2", "2"), ("2", "3")),
            METHODS,
        )
    )
    for row in rows:
        key = tuple(row[k] for k in KEYS)
        actor, mode, shape, workers, trial, method = key
        entry = (actor, mode, shape, (workers, trial), method)
        require(None not in row and None not in row.values() and entry in pending, key)
        pending.remove(entry)
        v = data[key] = {k: int(row[k]) for k in VALUES}
        n = 33 if shape == "alternating" else 28
        prepared, work = (
            (33, (33 - n) * 128 + n * 256)
            if method == "shared"
            else (2 * n, n * (128 + 256))
        )
        require(
            [v[k] for k in VALUES[:8]] == [64, 128, 256, n, n, 33, prepared, work], key
        )
        require(
            [v[k] for k in VALUES[8:11]]
            == ([170, 352, 160] if mode == "varied" else [192, 352, 0]),
            key,
        )
        for live, peak in [("pilot_live", "pilot_peak"), ("live_bytes", "peak_bytes")]:
            require(0 < v[live] <= v[peak] <= MAX_HEAP, key)
        require(min(v["rss_kib"], v["cpu_ns"], v["wall_ns"]) > 0, key)
        for field, stage in zip(HASHES, ("pilot", shape)):
            digest = row[field]
            require(re.fullmatch("[a-f0-9]{64}", digest), key)
            require(seen.setdefault((actor, mode, stage), digest) == digest, key)
    require(not pending, ("missing", pending))
    if reference is not None:
        require(seen == reference, "ranking changed from recorded bytes")
    return data, seen


def report(rows):
    print(
        "processes",
        len(rows),
        "pairs",
        len(rows) // 2,
        "rows_per_pass",
        len(rows) * 192,
    )
    print(
        "workers shape pairs method models vector_groups peak_MiB rss_MiB cpu_median_s wall_median_s"
    )
    for workers, shape in product(("1", "2"), SHAPES):
        keys = [
            k[:-1]
            for k in rows
            if k[3] == workers and k[2] == shape and k[-1] == "shared"
        ]
        buckets = [[rows[(*k, m)] for k in keys] for m in METHODS]
        for name, bucket in zip(METHODS, buckets):
            print(
                workers,
                shape,
                len(keys),
                name,
                bucket[0]["prepared"],
                bucket[0]["vector_groups"],
                f"{max(v['peak_bytes'] for v in bucket)/2**20:.3f}",
                f"{max(v['rss_kib'] for v in bucket)/1024:.3f}",
                *(
                    f"{median(v[k] for v in bucket)/1e9:.3f}"
                    for k in ["cpu_ns", "wall_ns"]
                ),
            )
        for clock in ("cpu_ns", "wall_ns"):
            savings = [100 * (1 - a[clock] / b[clock]) for a, b in zip(*buckets)]
            print(
                clock,
                "paired_saving_pct_min_median_max",
                *(f"{f(savings):.2f}" for f in (min, median, max)),
                "faster",
                sum(n > 0 for n in savings),
                "/",
                len(keys),
            )
    for method in METHODS:
        bucket = [v for k, v in rows.items() if k[-1] == method]
        print(
            method,
            "pilot_peak",
            max(v["pilot_peak"] for v in bucket),
            "confirm_peak",
            max(v["peak_bytes"] for v in bucket),
            "rss_kib",
            max(v["rss_kib"] for v in bucket),
            "headroom_bytes",
            MAX_HEAP - max(max(v["pilot_peak"], v["peak_bytes"]) for v in bucket),
        )
    for actor in ACTORS:
        keys = [
            k[:-1] for k in rows if k[0] == actor and k[3] == "2" and k[-1] == "shared"
        ]
        print(
            actor,
            "two_workers_total_shared_split_s",
            *(
                f"{sum(rows[(*k,m)][field] for k in keys)/1e9:.3f}"
                for field in ("cpu_ns", "wall_ns")
                for m in METHODS
            ),
        )


if __name__ == "__main__":
    data, digests = verify(read(INPUT))
    if len(sys.argv) > 1:
        data, _ = verify(read(Path(sys.argv[1])), digests)
    report(data)
