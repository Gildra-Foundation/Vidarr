"""Measure complete rank catalogs in fresh Rust processes. No gear ranking."""

import argparse
import csv
from hashlib import sha256
from math import isfinite
from pathlib import Path
from statistics import median

from measure_fury_storm_horizon import require
from measure_hybrid_scaling import PARAMS, measure

REPORT = Path(__file__).resolve().parents[2] / "docs/gildra-engine/fury-rotation/hybrid"
CASES = {"thane": ("thane-catalog", ["1024"]), "slayer": ("slayer-choices", [])}
HEADER = ["hero", "repeat", "workers", "groups", *PARAMS, "sha256"]


def schedule():
    for repeat, workers in ((1, 4), (2, 4), (3, 4), (1, 1)):
        for hero in (list(CASES) if repeat % 2 else reversed(CASES)):
            yield hero, repeat, workers, 1024


def digest(hero):
    return sha256((REPORT / CASES[hero][0] / "catalog.tsv").read_bytes()).hexdigest()


def run(binary, path):
    with path.open("x", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(HEADER)
        for job in schedule():
            hero, _, workers, _ = job
            data, stats = measure(
                [
                    (binary / f"fury_{hero}_catalog").resolve(),
                    str(workers),
                    *CASES[hero][1],
                ]
            )
            actual = sha256(data).hexdigest()
            require(actual == digest(hero), job)
            w.writerow([*job, *(stats[p] for p in PARAMS), actual])
            out.flush()


def check(path):
    results = {}
    with path.open(newline="") as f:
        reader = csv.reader(f, strict=True)
        require(next(reader, None) == HEADER, "catalog timing columns")
        for job, row in zip(schedule(), reader, strict=True):
            hero, rep, workers, _ = job
            require(row[:4] == list(map(str, job)) and len(row) == len(HEADER), job)
            require(row[-1] == digest(hero), job)
            wall, user, system, rss = map(float, row[4:-1])
            cpu = user + system
            require(
                all(isfinite(x) and x >= 0 for x in (wall, user, system, cpu, rss))
                and min(wall, cpu, rss) > 0,
                job,
            )
            results[hero, rep, workers] = (wall, cpu, rss / 1024)
    for hero in CASES:
        wall, cpu, rss = zip(*(results[hero, i, 4] for i in (1, 2, 3)))
        print(
            hero,
            "median wall s",
            median(wall),
            "CPU s",
            median(cpu),
            "peak MiB",
            max(rss),
            "first repeat 1/4 wall ratio",
            results[hero, 1, 1][0] / wall[0],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("EXAMPLES_DIR", "NEW_CSV"))
    mode.add_argument("--check", type=Path, metavar="CSV")
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.check or args.run[1])
