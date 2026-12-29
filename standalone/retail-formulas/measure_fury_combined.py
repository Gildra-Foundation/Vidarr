"""Replay both decision paths, including seeds outside the tuning runs."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
from statistics import median
from measure_fury_stream import (
    BUDGET,
    CASES,
    FIELDS,
    GROUPS,
    HYBRID,
    MARKETS,
    NAMES,
    PARAMS,
    checked,
    eligible,
    filename,
    measure,
    ranking,
    require,
    static_rows,
)

PRIOR = HYBRID / "stream-market/runs"


def trials():
    for trial in range(4):
        for i, name in enumerate(NAMES):
            for realm, (_, _, _, offset) in MARKETS.items():
                mode = "confirm" if trial == 3 else "combined"
                seed = 62000 + 100 * trial + 10 * i + offset
                if trial == 0:
                    seed = 56113 + offset if not i else 58001 + 10 * i + offset
                yield name, realm, trial, mode, seed, f"{name}-{realm}-{mode}-{trial}.tsv"


def record(exe, folder):
    exe = exe.resolve(strict=True)
    folder.mkdir()
    with (folder / "timings.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS)
        for name, realm, _, mode, seed, f in trials():
            market, digest, *_ = MARKETS[realm]
            checked(market, digest)
            path = CASES[name]
            frozen = (PRIOR / filename(name, realm, "static", 1)).read_bytes()
            data, stats = measure(
                [
                    exe,
                    "--profile",
                    path,
                    mode,
                    market,
                    str(BUDGET),
                    "8",
                    str(seed),
                    str(GROUPS),
                    "32",
                ]
            )
            require(static_rows(data) == frozen, "changed forecast")
            (folder / f).write_bytes(data)
            writer.writerow(
                [
                    f,
                    8,
                    seed,
                    GROUPS,
                    *[stats[k] for k in PARAMS],
                    sha256(data).hexdigest(),
                    sha256(path.read_bytes()).hexdigest(),
                    digest,
                ]
            )
            out.flush()
            print(f, stats["wall_s"], flush=True)


def check(folder):
    from math import isfinite

    carts = {r: eligible(r) for r in MARKETS}
    results = {}
    controls = {}
    speeds = []
    repeated = 0
    with (folder / "timings.csv").open() as src:
        reader = csv.DictReader(src)
        require(tuple(reader.fieldnames) == FIELDS, "combined columns")
        for (name, realm, trial, mode, seed, f), row in zip(
            trials(), reader, strict=True
        ):
            require(
                tuple(row[k] for k in FIELDS[:4]) == (f, "8", str(seed), str(GROUPS)), f
            )
            require(
                row["market_sha256"] == MARKETS[realm][1]
                and row["actor_sha256"] == sha256(CASES[name].read_bytes()).hexdigest(),
                f,
            )
            require(
                all(isfinite(float(row[k])) and float(row[k]) >= 0 for k in PARAMS)
                and int(row["max_rss_kib"]) > 0
                and float(row["wall_s"]) > 0,
                f,
            )
            data = checked(folder / f, row["sha256"])
            key = (name, realm)
            frozen = (PRIOR / filename(name, realm, "static", 1)).read_bytes()
            pilot, verified = ranking(data, carts[realm], realm, seed, mode, frozen)
            if mode == "confirm":
                controls[key] = next(iter(verified))
                continue
            if trial == 0:
                prior = (PRIOR / filename(name, realm, "paired", 8)).read_bytes()
                require(
                    data.splitlines()[:13] == prior.splitlines()[:13], "pilot changed"
                )
            repeat = len(data.splitlines()) == 19
            repeated += repeat
            results.setdefault(key, []).append(
                (next(iter(pilot)), next(iter(verified)), repeat)
            )
            speeds.append(
                (
                    float(row["wall_s"]),
                    float(row["user_s"]) + float(row["sys_s"]),
                    int(row["max_rss_kib"]),
                )
            )
    matches = 0
    for key, run in results.items():
        matches += sum(v == controls[key] for _, v, _ in run)
        print(
            *key,
            "confirmed",
            controls[key],
            "verified",
            [v for _, v, _ in run],
            "refined",
            sum(x for _, _, x in run),
        )
    wall, cpu, rss = zip(*speeds)
    print(
        "matches",
        matches,
        "of",
        len(speeds),
        "refined",
        repeated,
        "median wall",
        round(median(wall), 4),
        "range",
        min(wall),
        max(wall),
        "median CPU",
        round(median(cpu), 4),
        "peak KiB",
        max(rss),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--record", type=Path, metavar="FURY_STATIC_SCREEN")
    args = parser.parse_args()
    if args.record:
        record(args.record, args.folder)
    check(args.folder)
