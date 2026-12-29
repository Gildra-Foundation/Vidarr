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
    measurements,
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


def run(binary, folder, schedule=cases):
    binary = binary.resolve(strict=True)
    for fixture, digest, _, _ in MARKETS.values():
        checked(fixture, digest)
    folder.mkdir()
    with (folder / "timings.csv").open("x", newline="") as src:
        writer = csv.writer(src, lineterminator="\n")
        writer.writerow(HEADER)
        for name, fixture, _, mode, _, seed in schedule():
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


def full_leader(archive, carts, realm):
    digest = measurements(archive, realm)["full"][2]
    control = read(checked(archive / "full.tsv", digest), carts, realm)
    require(set(control) == {"full"}, "control")
    return next(iter(control["full"]))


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
    job = f"pick{trial}"
    digest = measurements(archive, realm)[job][2]
    original = ("\n".join(first) + "\n").encode()
    require(
        original == checked(archive / f"{job}.tsv", digest),
        "changed forecast or pilot",
    )
    pilot_rows = read(original, carts, realm)
    require(list(pilot_rows) == ["static", "pick"], "pilot stages")
    pilot = pilot_rows["pick"]
    purchases = set(pilot_rows["static"])
    require(
        0 not in purchases
        and len(purchases) == min(5, len(carts) - 1)
        and set(pilot) == purchases | {0},
        "pilot finalists",
    )
    close = sum(int(row["contender"]) for row in pilot.values()) > 1
    require(refining == (close or mode == "confirm"), "policy")
    if not refining:
        return "pick", pilot
    again = read("\n".join(second).encode(), carts, realm)
    require(set(again) == {"pick"} and set(again["pick"]) == set(pilot), "finalists")
    return "refined", again["pick"]


def observations(folder, schedule):
    with (folder / "timings.csv").open() as src:
        reader = csv.reader(src)
        require(next(reader, None) == HEADER, "header")
        for (name, _, realm, mode, trial, seed), row in zip(
            schedule(), reader, strict=True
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
            yield (name, realm, mode, trial, seed), data, (
                wall,
                user + sys_cpu,
                kib / 1024,
            )


def summary(costs):
    for label, rows in costs.items():
        wall, cpu, rss = zip(*rows)
        print(
            label, "seconds, CPU seconds, peak MiB", median(wall), median(cpu), max(rss)
        )


def check(folder):
    carts = {realm: eligible(realm) for realm in MARKETS}
    costs = {}
    repeat = {}
    controls = {
        realm: full_leader(fixture.parent, carts[realm], realm)
        for realm, (fixture, *_) in MARKETS.items()
    }
    for (name, realm, mode, trial, seed), data, cost in observations(folder, cases):
        stage, result = rounds(data, realm, seed, trial, mode, carts[realm])
        if mode == "adaptive":
            repeat[realm, trial] = data if stage == "refined" else None
        elif repeat[realm, trial]:
            require(repeat[realm, trial] == data, "different confirmation")
        costs.setdefault((realm, mode), []).append(cost)
        # A different control winner is a measured outcome, never an
        # invalid file. Include pilots which did not need refinement.
        winner = next(iter(result))
        control = controls[realm]
        print(
            name,
            stage,
            "winner",
            winner,
            "gain_pct",
            result[winner]["gain_pct"],
            "contenders",
            sum(int(x["contender"]) for x in result.values()),
            "control",
            control,
            "in_finalists",
            control in result,
            "same_winner",
            control == winner,
        )
    summary(costs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_FOLDER"))
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.check or args.run[1])
