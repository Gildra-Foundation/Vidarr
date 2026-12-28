"""Cold paired pull measurements. --check validates a frozen bundle offline."""

import argparse
import csv
from hashlib import sha256
from math import isfinite
from pathlib import Path
from statistics import mean

from measure_fury_storm_horizon import (
    HEADER,
    COLUMNS,
    META,
    Case,
    check_pair,
    read,
    require,
)
from measure_hybrid_scaling import PARAMS, measure

STARTS = ("melee-bins", "melee", "charge", "delay", "spread")
PAIRS = ("odyn", "massacre")
OUTPUT = "start," + HEADER


def cases():
    for start in STARTS:
        bins = 48 if start == "melee-bins" else 1
        yield start, Case(
            "exact",
            "odyn",
            6,
            bins,
            "exact",
            limit=2_000_000 if start == "spread" else 100_000,
        )
        yield start, Case("short", "odyn", 6, bins, seed=713031, groups=4096)
        for pair in PAIRS:
            yield start, Case("medium", pair, 120, bins, seed=713031, groups=4096)
        if start in ("melee", "delay", "spread"):
            for seconds in (30, 300):
                yield start, Case(
                    "medium", "odyn", seconds, bins, seed=713031, groups=4096
                )
        if start in ("charge", "delay", "spread"):
            for pair in PAIRS:
                yield start, Case(
                    "independent", pair, 120, bins, seed=821079, groups=16384
                )
    for name, workers in (("fast", 4), ("serial", 1)):
        for start in ("delay", "spread"):
            yield start, Case(
                name, "odyn", 120, 1, seed=532019, groups=512, workers=workers
            )


def run(binary, folder):
    binary = binary.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "measurements.csv").open("x", newline="") as times, (
        folder / "predictions.csv"
    ).open("x") as predictions:
        writer = csv.writer(times, lineterminator="\n")
        writer.writerow(["start", *META])
        print("series," + OUTPUT, file=predictions)
        for start, c in cases():
            # The pull CLI takes the start policy in place of the bin count.
            command = c.command(binary)
            command[3] = start
            data, perf = measure(command)
            header, *lines = data.decode().splitlines()
            require(header == OUTPUT and len(lines) == 2, (start, c))
            for line in lines:
                print(c.series, line, sep=",", file=predictions)
            writer.writerow(
                [
                    start,
                    *c.key,
                    c.workers,
                    *(perf[k] for k in PARAMS),
                    sha256(data).hexdigest(),
                ]
            )
            times.flush()
            predictions.flush()
            print(start, *c.key, perf["wall_s"], perf["max_rss_kib"], flush=True)


def summarize(results, costs):
    for series in dict.fromkeys(k[1] for k in results):
        subset = [v for k, v in costs.items() if k[1] == series]
        print(
            series,
            len(subset),
            "processes, wall s",
            sum(t[0] for t in subset),
            "cpu s",
            sum(t[1] + t[2] for t in subset),
            "peak MiB",
            max(t[3] for t in subset) / 1024,
        )
    diffs = {}
    for key, pair in results.items():
        start, series, name, duration = key
        a, b = pair
        print(
            *key,
            "DPS",
            a["dps"],
            b["dps"],
            "gain % / SE pp",
            b["gain_pct"],
            b["gain_se_pp"],
        )
        ref = {"short": "exact", "medium": "independent", "fast": "independent"}.get(
            series
        )
        reference = results.get((start, ref, name, duration))
        if reference is None:
            continue
        dps, gains = diffs.setdefault((series, ref), ([], []))
        for r, q in zip(pair, reference, strict=True):
            if q["status"] == "ok":
                dps.append(abs(100 * (float(r["dps"]) / float(q["dps"]) - 1)))
        if reference[1]["gain_pct"]:
            gains.append(abs(float(b["gain_pct"]) - float(reference[1]["gain_pct"])))
    for (series, ref), (dps, gains) in diffs.items():
        for label, values in (("DPS %", dps), ("gain pp", gains)):
            if values:
                print(
                    series,
                    "vs",
                    ref,
                    len(values),
                    label,
                    "mean/max",
                    mean(values),
                    max(values),
                )


def check(folder):
    predictions = read(folder / "predictions.csv", ["series", "start", *COLUMNS])
    times = read(folder / "measurements.csv", ["start", *META])
    schedule = list(cases())
    require(
        len(predictions) == 2 * len(schedule) and len(times) == len(schedule),
        "coverage",
    )
    costs, results, full = {}, {}, {}
    for j, ((start, c), timing) in enumerate(zip(schedule, times, strict=True)):
        key = (start, *c.key)
        require(
            key not in costs
            and tuple(timing.values())[:5] == tuple(map(str, (*key, c.workers))),
            key,
        )
        costs[key] = perf = tuple(float(timing[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in perf)
            and min(perf[0], perf[1] + perf[2], perf[3]) > 0,
            key,
        )
        rows = predictions[2 * j : 2 * j + 2]
        require(all(r["start"] == start for r in rows), key)
        raw = (
            "\n".join(
                [OUTPUT, *(",".join([start, *(r[k] for k in COLUMNS)]) for r in rows)]
            )
            + "\n"
        )
        require(sha256(raw.encode()).hexdigest() == timing["sha256"], key)
        for row in rows:
            del row["start"]
        check_pair(c, rows)
        require(all(r["status"] == "ok" for r in rows), key)
        results[key] = rows
        # A change in the paired baseline must not change the full build.
        identity = (start, c.seconds, c.mode, c.seed, c.groups, c.limit)
        values = tuple(
            rows[1][k] for k in COLUMNS[9:] if k not in ("gain_pct", "gain_se_pp")
        )
        require(full.setdefault(identity, values) == values, ("full profile", key))

    def replay(start, series):
        return [
            tuple(row[k] for k in COLUMNS)
            for row in results[start, series, "odyn", 120_000_000]
        ]

    for start in ("delay", "spread"):
        require(replay(start, "serial") == replay(start, "fast"), "worker count")
    print(len(results), "processes verified")
    summarize(results, costs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", nargs=2, type=Path, metavar=("BINARY", "NEW_FOLDER"))
    action.add_argument("--check", type=Path, metavar="FOLDER")
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.run[1] if args.run else args.check)
