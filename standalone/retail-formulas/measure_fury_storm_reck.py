"""Reproduce the Rust cooldown comparison or audit its recorded rows offline.

--run takes binaries built at 9e631acf, ec03b17c and 27926122, in that order.
The matrix reference is evaluated before enabling either optimization.
"""

import argparse
import csv
from hashlib import sha256
from itertools import permutations
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import median, mean

from measure_hybrid_scaling import PARAMS, measure
from measure_fury_storm_wounds import following_seed

PROFILES = ("lattice", "compact", "proc", "extended")
HP = ("100", "15")
VARIANTS = ("reck", "abandon", "base")
# workers, initial seed, groups, warmup, weapon phase bins (0 means Five/1)
CONFIG = {
    "matrix": (1, 0, 0, 0, 0),
    "serial": (1, 913403, 32, 4, 0),
    "coarse": (4, 913403, 32, 4, 0),
    "check": (4, 637082, 256, 8, 0),
    "fast": (4, 913403, 32, 4, 24),
    "precise": (4, 618107, 128, 8, 24),
    "independent": (4, 816043, 512, 8, 48),
    "same_grid": (4, 816043, 512, 8, 24),
    "adaptive": (4, 913403, 32, 4, 24),
}
COMMON = "profile,health,variant,dps,gain_pct,reck_per_s,reck_uptime,avatar_uptime,overlap,grant_per_s,overflow_per_s,generated,refunded,spent,wasted,power_per_s,lightning_dps,sudden_per_s,execute_per_s,wounds_dps,wounds_weight_per_s,bath_per_s,bath_direct,bath_bleed,bath_ticks_per_s,crush_per_s,crush_dps"
HEADERS = {
    "matrix": COMMON + ",states,links,residual",
    "samples": COMMON
    + ",bath_carry_per_s,wounds_carry_per_s,se,bath_bleed_se,wounds_se,gain_se_pp,steps,seed,groups,warmup,cycles,bins",
    "limits": "profile,health,variant,error",
}
KEY = ["build", "series", "profile", "health"]
PERF = [*KEY, "workers", *PARAMS, "sha256"]
BUILDS = ("prior", "parent", "cache")


def cases():
    for build in ("prior", "cache"):

        def series(name, profiles):
            for profile in profiles:
                for hp in HP:
                    yield build, name, profile, hp

        yield from series("matrix", ("lattice", "extended"))
        for name in ("serial", "coarse"):
            yield from series(name, PROFILES)
        if build == "prior":
            yield from series("matrix", ("compact", "proc"))
        yield from series("check", PROFILES[:1])
        for name in ("fast", "precise", "independent"):
            yield from series(name, PROFILES[1:])
        yield from series("same_grid", PROFILES[-1:])
    for i, order in enumerate(permutations(BUILDS), 1):
        for build in order:
            for hp in HP:
                yield build, f"speed{i}", "extended", hp
    for profile in PROFILES[1:]:
        for hp in HP:
            yield "cache", "adaptive", profile, hp


def config(series):
    return CONFIG["fast" if series.startswith("speed") else series]


def command(binaries, case):
    build, series, profile, hp = case
    args = [binaries[build], profile, hp]
    if series == "matrix":
        return args + ["matrix"]
    workers, seed, n, warmup, bins = config(series)
    return args + [
        "adaptive" if series == "adaptive" else "sample",
        *map(str, (workers, seed, n, warmup, 64, bins)),
    ]


def table(case):
    _, series, profile, hp = case
    if series != "matrix":
        return "samples"
    if profile == "lattice" or (profile, hp) == ("compact", "15"):
        return "matrix"
    return "limits"


def require(condition, case):
    if not condition:
        raise ValueError(f"invalid Storm cooldown comparison {case}")


def save(folder, execute):
    folder.mkdir()
    tables = {key: ["build,series," + header] for key, header in HEADERS.items()}
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.DictWriter(out, PERF, lineterminator="\n")
        writer.writeheader()
        for case in cases():
            data, cost = execute(case)
            h, *rows = data.decode().splitlines()
            name = table(case)
            require(h == HEADERS[name], case)
            tables[name].extend(",".join([*case[:2], r]) for r in rows)
            writer.writerow(
                dict(
                    zip(KEY, case),
                    workers=config(case[1])[0],
                    **cost,
                    sha256=sha256(data).hexdigest(),
                )
            )
    for key, lines in tables.items():
        (folder / f"{key}.csv").write_text("\n".join(lines) + "\n")


def records(folder, key, header):
    with (folder / f"{key}.csv").open() as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames == header, key)
        for row in reader:
            require(None not in row and None not in row.values(), key)
            yield tuple(row[k] for k in KEY), row


def check_pair(case, rows, grouped):
    build, series, profile, hp = case
    if table(case) == "limits":
        expected = (
            "UnsupportedTalent(136451)"
            if profile == "extended"
            else "Chain(TooManyStates)"
        )
        variant = "abandon" if profile == "compact" else "reck"
        require(
            len(rows) == 1
            and rows[0]["error"] == expected
            and rows[0]["variant"] == variant,
            case,
        )
        return
    require(tuple(r["variant"] for r in rows) == VARIANTS, case)
    if series == "serial":
        require(rows == grouped[build, "coarse", profile, hp], case)
    if series.startswith("speed"):
        ref = build if build != "parent" else "cache"
        require(rows == grouped[ref, "fast", profile, hp], case)
    if build == "cache" and series != "adaptive":
        old = grouped["prior", series, profile, hp]
        for a, b in zip(rows, old):
            for k, v in a.items():
                if v != b[k]:
                    require(
                        k
                        not in {
                            "seed",
                            "steps",
                            "groups",
                            "variant",
                            "profile",
                            "health",
                        }
                        and abs(float(v) - float(b[k])) < 1e-9,
                        (case, k),
                    )
    _, seed, n, warmup, bins = config(series)
    if series == "adaptive":
        fast = grouped[build, "fast", profile, hp]
        worst = max(float(r["gain_se_pp"]) for r in fast)
        seed = following_seed(seed, n)
        n = max(32, min(512, ceil(n * (worst / 0.08) ** 2)))
    base = float(rows[0]["dps"])
    require(base > 0, case)
    for row in rows:
        x = {k: float(v) for k, v in row.items() if k not in {"variant", "profile"}}
        require(all(map(isfinite, x.values())), case)

        def close(a, b):
            require(isclose(a, b, abs_tol=1e-8), case)

        close(x["gain_pct"], 100 * (x["dps"] / base - 1))
        require(
            0 < x["avatar_uptime"] < 1
            and x["power_per_s"] > 0
            and x["lightning_dps"] > 0,
            case,
        )
        if row["variant"] == "base":
            require(x["reck_per_s"] == x["overlap"] == 0, case)
        else:
            require(
                90 <= 1 / x["reck_per_s"] < 93
                and 0 < x["overlap"] < min(x["reck_uptime"], x["avatar_uptime"]),
                case,
            )
        close(x["reck_uptime"], 12 * x["reck_per_s"])
        enabled = row["variant"] == "abandon"
        close(x["grant_per_s"], 50 * x["reck_per_s"] if enabled else 0)
        require(
            0 <= x["overflow_per_s"] <= min(x["grant_per_s"], x["wasted"]) + 1e-10, case
        )
        for k in (
            "bath_per_s",
            "bath_direct",
            "bath_bleed",
            "crush_dps",
            "crush_per_s",
        ):
            require(x[k] > 0 if enabled else x[k] == 0, (case, k))
        close(x["bath_ticks_per_s"] + x.get("bath_carry_per_s", 0), 2 * x["bath_per_s"])
        procs = profile in ("proc", "extended")
        require(x["sudden_per_s"] > 0 if procs else x["sudden_per_s"] == 0, case)
        require(
            x["execute_per_s"] > 0 if procs or hp == "15" else x["execute_per_s"] == 0,
            case,
        )
        wounds = profile == "extended"
        require(x["wounds_dps"] > 0 if wounds else x["wounds_dps"] == 0, case)
        close(
            x["wounds_weight_per_s"] + x.get("wounds_carry_per_s", 0),
            6 * x["execute_per_s"] if wounds else 0,
        )
        if series == "matrix":
            require(0 < x["states"] <= x["links"] and 0 <= x["residual"] < 1e-9, case)
            close(x["generated"] + x["refunded"], x["spent"] + x["wasted"])
        else:
            require(
                (int(row["seed"]), x["groups"], x["warmup"], x["cycles"], x["bins"])
                == (seed, n, warmup, 64, bins),
                case,
            )
            require(
                x["steps"] > 0
                and x["se"] > 0
                and min(x["gain_se_pp"], x["wounds_se"], x["bath_bleed_se"]) >= 0,
                case,
            )


def check(folder):
    grouped = {case: [] for case in cases()}
    costs = {}
    for name, header in HEADERS.items():
        for case, row in records(folder, name, ["build", "series", *header.split(",")]):
            require(case in grouped and table(case) == name, case)
            del row["build"], row["series"]
            grouped[case].append(row)
    for case, cost in records(folder, "measurements", PERF):
        require(case in grouped and case not in costs, case)
        costs[case] = cost
        require(int(cost["workers"]) == config(case[1])[0], case)
        require(float(cost["user_s"]) + float(cost["sys_s"]) > 0, case)
        for k in PARAMS:
            value = float(cost[k])
            require(
                isfinite(value)
                and (value >= 0 if k in ("sys_s", "user_s") else value > 0),
                case,
            )
    require(costs.keys() == grouped.keys(), "measurements")
    for case, rows in grouped.items():
        raw = (
            "\n".join([HEADERS[table(case)], *(",".join(r.values()) for r in rows)])
            + "\n"
        )
        require(sha256(raw.encode()).hexdigest() == costs[case]["sha256"], case)
        check_pair(case, rows, grouped)
    return grouped, costs


def summary(folder):
    grouped, costs = check(folder)
    for build in BUILDS:
        runs = [
            [costs[build, f"speed{i}", "extended", hp] for hp in HP]
            for i in range(1, 7)
        ]

        def timing(*keys):
            return median(sum(float(c[k]) for c in run for k in keys) for run in runs)

        print(
            build,
            "median wall",
            timing("wall_s"),
            "CPU",
            timing("user_s", "sys_s"),
            "peak KiB",
            max(int(c["max_rss_kib"]) for run in runs for c in run),
        )
    for mode in ("fast", "precise", "adaptive"):
        for profiles in (PROFILES[-1:], PROFILES[1:]):
            gaps = []
            se = []
            elapsed = 0.0
            for profile in profiles:
                for hp in HP:
                    case = "cache", mode, profile, hp
                    elapsed += float(costs[case]["wall_s"])
                    ref = grouped["cache", "independent", profile, hp]
                    for r, control in zip(grouped[case][1:], ref[1:]):
                        gaps.append(
                            abs(float(r["gain_pct"]) - float(control["gain_pct"]))
                        )
                        se.append(float(r["gain_se_pp"]))
            print(
                mode,
                profiles,
                "wall",
                elapsed,
                "gain MAE",
                mean(gaps),
                "max",
                max(gaps),
                "max SE",
                max(se),
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--run", type=Path, nargs=3, metavar=("PRIOR", "PARENT", "CACHE"))
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    if args.run:
        binaries = dict(zip(BUILDS, (b.resolve() for b in args.run)))
        save(args.folder, lambda case: measure(command(binaries, case)))
    summary(args.folder)
