"""Freeze the streamed top five before any verification. Linux, local Rust only."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
from measure_fury_profiles import CASES, HYBRID
from measure_fury_static_screen import (
    BUDGET,
    MARKETS,
    PARAMS,
    US,
    checked,
    eligible,
    measure,
    read,
    require,
)

GROUPS = 4096
NAMES = ("Elkardia", "build1", "build2", "build3")
FIELDS = (
    "file",
    "workers",
    "seed",
    "groups",
    *PARAMS,
    "sha256",
    "actor_sha256",
    "market_sha256",
)


def schedule():
    # Complete all forecasts before any sampled comparison. Recompute the
    # same selection inside the timed cold command, checking its output.
    for mode in ("static", "paired", "adaptive", "full"):
        for i, name in enumerate(NAMES):
            for realm, (_, _, _, offset) in MARKETS.items():
                if mode in ("adaptive", "full") and (not i or realm != US):
                    continue
                seed = 56113 + offset if not i else 58001 + 10 * i + offset
                if mode == "full":
                    seed += 3
                for workers in ((1, 8) if mode == "static" else (8,)):
                    yield name, realm, mode, workers, (0 if mode == "static" else seed)


def filename(name, realm, mode, workers):
    return f"{name}-{realm}-{mode}-{workers}.tsv"


def record(exe, folder):
    exe = exe.resolve(strict=True)
    for fixture, digest, _, _ in MARKETS.values():
        checked(fixture, digest)
    folder.mkdir()
    with (folder / "timings.csv").open("x", newline="") as src:
        writer = csv.writer(src, lineterminator="\n")
        writer.writerow(FIELDS)
        for name, realm, mode, workers, seed in schedule():
            path = CASES[name]
            market, digest, *_ = MARKETS[realm]
            cmd = [exe, "--profile", path, mode, market, str(BUDGET), str(workers)]
            if seed:
                cmd.extend((str(seed), str(GROUPS), "32"))
            data, stats = measure(cmd)
            f = filename(name, realm, mode, workers)
            (folder / f).write_bytes(data)
            writer.writerow(
                [
                    f,
                    workers,
                    seed,
                    GROUPS if seed else 0,
                    *[stats[k] for k in PARAMS],
                    sha256(data).hexdigest(),
                    sha256(path.read_bytes()).hexdigest(),
                    digest,
                ]
            )
            src.flush()
            print(f, stats["wall_s"], flush=True)
            if mode == "static" and workers == 8:
                require(
                    data == (folder / filename(name, realm, mode, 1)).read_bytes(),
                    "parallel drift",
                )
            if mode in ("paired", "adaptive"):
                require(
                    static_rows(data)
                    == (folder / filename(name, realm, "static", 1)).read_bytes(),
                    "prediction drift",
                )


def static_rows(data):
    lines = data.splitlines()[:7]
    return b"".join(b"\t".join(line.split(b"\t")[:12]) + b"\n" for line in lines)


def ranking(data, carts, realm, seed, mode, frozen):
    from measure_gear_pairs import pair_decision

    require(static_rows(data) == frozen, "changed frozen purchases")
    lines = data.splitlines()
    require(len(lines) in (13, 19), "round count")
    suffix = [b"seed", b"groups"]
    if mode in ("paired", "combined"):
        suffix.extend((b"pick_index", b"vs_pick_pct", b"vs_pick_se_pp"))
    require(lines[1].split(b"\t")[12:] == suffix, "round columns")
    require(
        all(line.split(b"\t")[12:] == [b"-"] * len(suffix) for line in lines[2:7]),
        "sampled data before freeze",
    )
    pilot = None
    ids = set(read(frozen, carts, realm)["static"]) | {0}
    require(len(ids) == 6, "cohort")
    stages = ("pick", "refined") if len(lines) == 19 else ("pick",)
    for i, stage in enumerate(stages):
        block = lines[7 + 6 * i : 13 + 6 * i]
        origin = (seed + i * GROUPS * (0x9E3779B97F4A7C15 << 32)) % (1 << 64)
        params = [str(origin), str(GROUPS * (4**i))]
        for line in block:
            fields = line.decode().split("\t")
            require(
                len(fields) == 12 + len(suffix)
                and fields[0] == stage
                and fields[12:14] == params,
                ("stream", stage),
            )
        raw = b"\n".join(
            [
                *frozen.splitlines()[:2],
                *(
                    b"\t".join(row.split(b"\t")[:12]).replace(
                        b"refined\t", b"pick\t", 1
                    )
                    for row in block
                ),
            ]
        )
        result = read(raw, carts, realm)["pick"]
        require(set(result) == ids, "cohort changed")
        if i == 0:
            pilot = result
    if mode in ("paired", "combined"):
        repeated, leader = pair_decision(data, combined=mode == "combined")
        require(
            int(leader) == next(iter(result)) and repeated == bool(len(stages) - 1),
            "paired decision",
        )
    elif mode == "confirm":
        require(len(stages) == 2, "missing confirmation")
    else:
        require(
            any(row["contender"] == "1" for row in list(pilot.values())[1:])
            == (len(stages) == 2),
            "marginal decision",
        )
    return pilot, result


def check(folder):
    from math import isfinite
    from statistics import mean

    carts = {r: eligible(r) for r in MARKETS}
    forecasts = {}
    paired = {}
    costs = {}
    all_errors = []
    with (folder / "timings.csv").open() as src:
        reader = csv.DictReader(src)
        require(tuple(reader.fieldnames) == FIELDS, "manifest")
        for (name, realm, mode, workers, seed), row in zip(
            schedule(), reader, strict=True
        ):
            f = filename(name, realm, mode, workers)
            require(
                (f, str(workers), str(seed), str(GROUPS if seed else 0))
                == tuple(row[k] for k in FIELDS[:4]),
                f,
            )
            require(
                row["actor_sha256"] == sha256(CASES[name].read_bytes()).hexdigest(), f
            )
            require(row["market_sha256"] == MARKETS[realm][1], f)
            require(
                all(isfinite(float(row[k])) and float(row[k]) >= 0 for k in PARAMS)
                and int(row["max_rss_kib"]) > 0
                and float(row["wall_s"]) > 0,
                f,
            )
            data = checked(folder / f, row["sha256"])
            key = name, realm
            costs[key, mode] = float(row["wall_s"])
            if mode == "static":
                require(forecasts.setdefault(key, data) == data, "parallel drift")
                parsed = read(data, carts[realm], realm)["static"]
                require(len(parsed) == 5 and 0 not in parsed, "purchase count")
                if name == "Elkardia":
                    require(
                        data == (MARKETS[realm][0].parent / "static1.tsv").read_bytes(),
                        "old selection",
                    )
            elif mode == "full":
                scores = read(data, carts[realm], realm)["full"]
                leader = next(iter(scores))
                picks = read(forecasts[key], carts[realm], realm)["static"]
                _, verified = paired[key]
                outside = [
                    i
                    for i, r in scores.items()
                    if r["contender"] == "1" and i not in verified
                ]
                errors = [
                    abs(verified[i]["gain_pct"] - scores[i]["gain_pct"]) for i in picks
                ]
                all_errors.extend(errors)
                print(
                    name,
                    realm,
                    "outside contenders",
                    outside,
                    "rank",
                    list(picks).index(leader) + 1 if leader in picks else "outside",
                    "verified",
                    next(iter(verified)),
                    "full",
                    leader,
                    "gain MAE pp",
                    round(mean(errors), 6),
                    "max",
                    round(max(errors), 6),
                    "full/paired wall",
                    round(costs[key, mode] / costs[key, "paired"], 2),
                )
            else:
                result = ranking(data, carts[realm], realm, seed, mode, forecasts[key])
                if mode == "paired":
                    paired[key] = result
                    if name == "Elkardia":
                        require(
                            data
                            == (
                                HYBRID / f"gear-selection/pairs/{realm}-paired-1.tsv"
                            ).read_bytes(),
                            "regression",
                        )
                else:
                    require(result[0] == paired[key][0], "pilot mismatch")
                    print(
                        name,
                        realm,
                        "paired leader",
                        next(iter(paired[key][1])),
                        "adaptive leader",
                        next(iter(result[1])),
                    )
    print(
        "verified purchases", len(all_errors), "gain MAE pp", round(mean(all_errors), 6)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--record", type=Path, metavar="FURY_STATIC_SCREEN")
    args = parser.parse_args()
    if args.record:
        record(args.record, args.folder)
    check(args.folder)
