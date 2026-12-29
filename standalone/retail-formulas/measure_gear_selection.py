"""Replay the two prepared plate markets with a frozen first round."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
from statistics import median
from math import isfinite

from measure_fury_static_screen import (
    BUDGET,
    MARKETS,
    PARAMS,
    SEEDS,
    checked,
    eligible,
    measure,
    read,
    require,
)

GROUPS = 4096
HEADER = ["file", "workers", "seed", "groups", *PARAMS, "sha256"]


def cases():
    for trial, seed in enumerate(SEEDS, 1):
        for realm, (fixture, _, _, offset) in MARKETS.items():
            for mode in ("adaptive", "confirm"):
                yield f"{realm}-{mode}-{trial}.tsv", fixture, realm, mode, trial, seed + offset


def run(binary, folder):
    binary = binary.resolve(strict=True)
    for fixture, digest, _, _ in MARKETS.values():
        checked(fixture, digest)
    folder.mkdir()
    with (folder / "timings.csv").open("x", newline="") as src:
        writer = csv.writer(src, lineterminator="\n")
        writer.writerow(HEADER)
        for name, fixture, _, mode, _, seed in cases():
            data, stats = measure(
                [binary, mode, fixture, str(BUDGET), "8", str(seed), str(GROUPS), "32"]
            )
            (folder / name).write_bytes(data)
            writer.writerow(
                [
                    name,
                    8,
                    seed,
                    GROUPS,
                    *[stats[k] for k in PARAMS],
                    sha256(data).hexdigest(),
                ]
            )
            src.flush()
            print(name, stats["wall_s"], flush=True)


def rounds(data, realm, seed, trial, mode, carts):
    header, columns, *lines = data.decode().splitlines()
    require(columns.endswith("\tseed\tgroups"), "columns")
    prefix = [header, columns.rsplit("\t", 2)[0]]
    first = prefix.copy()
    second = prefix.copy()
    # SplitMix64 blocks already assigned to the pilot must not be used again.
    next_seed = (seed + GROUPS * (0x9E3779B97F4A7C15 << 32)) % (1 << 64)
    refining = False
    for line in lines:
        content, s, n = line.rsplit("\t", 2)
        stage = content.split("\t")[0]
        if stage == "refined":
            refining = True
            require((s, n) == (str(next_seed), str(4 * GROUPS)), "stream")
            second.append(content.replace("refined\t", "pick\t", 1))
        else:
            require(not refining, "order")
            require(
                (s, n)
                == (("-", "-") if stage == "static" else (str(seed), str(GROUPS))),
                "pilot",
            )
            first.append(content)
    archive = MARKETS[realm][0].parent
    original = ("\n".join(first) + "\n").encode()
    require(
        original == (archive / f"pick{trial}.tsv").read_bytes(),
        "changed forecast or pilot",
    )
    pilot = read(original, carts, realm)["pick"]
    close = sum(int(row["contender"]) for row in pilot.values()) > 1
    require(refining == (close or mode == "confirm"), "policy")
    if not refining:
        return None
    again = read("\n".join(second).encode(), carts, realm)
    require(set(again) == {"pick"} and set(again["pick"]) == set(pilot), "finalists")
    return again["pick"]


def check(folder):
    carts = {realm: eligible(realm) for realm in MARKETS}
    costs = {}
    repeat = {}
    for realm, (fixture, *_) in MARKETS.items():
        full = read((fixture.parent / "full.tsv").read_bytes(), carts[realm], realm)[
            "full"
        ]
        print("control", realm, next(iter(full)))
    with (folder / "timings.csv").open() as src:
        reader = csv.reader(src)
        require(next(reader) == HEADER, "header")
        for (name, _, realm, mode, trial, seed), row in zip(
            cases(), reader, strict=True
        ):
            require(
                len(row) == len(HEADER)
                and row[:4] == [name, "8", str(seed), str(GROUPS)],
                name,
            )
            wall, user, sys_cpu, kib = map(float, row[4:8])
            require(
                all(isfinite(v) and v >= 0 for v in (wall, user, sys_cpu, kib))
                and min(wall, user + sys_cpu, kib) > 0,
                name,
            )
            data = (folder / name).read_bytes()
            require(sha256(data).hexdigest() == row[-1], name)
            result = rounds(data, realm, seed, trial, mode, carts[realm])
            if mode == "adaptive":
                repeat[realm, trial] = data if result else None
            elif repeat[realm, trial]:
                require(repeat[realm, trial] == data, "different confirmation")
            costs.setdefault((realm, mode), []).append(
                (wall, user + sys_cpu, kib / 1024)
            )
            if result:
                winner = next(iter(result))
                print(
                    name,
                    winner,
                    result[winner]["gain_pct"],
                    "contenders",
                    sum(int(x["contender"]) for x in result.values()),
                )
    for label, rows in costs.items():
        wall, cpu, rss = zip(*rows)
        print(
            label, "seconds, CPU seconds, peak MiB", median(wall), median(cpu), max(rss)
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_FOLDER"))
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.check or args.run[1])
