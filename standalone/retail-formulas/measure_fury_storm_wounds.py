"""Measure the local Rust Storm/Wounds example, or audit a saved bundle offline."""

import argparse
import csv
from hashlib import sha256
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import median, mean

from measure_hybrid_scaling import measure, PARAMS

EXPLORATORY = range(1, 13)
HELD_OUT = range(13, 21)


def following_seed(seed, n):
    return (seed + n * (0x9E3779B97F4A7C15 << 32)) % (1 << 64)


# workers, initial seed, batches, warmup, weapon bins (zero uses Five/1)
CONFIG = {
    "matrix": (1, 0, 0, 0, 0),
    "serial": (1, 90371, 32, 4, 0),
    "coarse": (4, 90371, 32, 4, 0),
    "check": (4, 312907, 128, 8, 0),
    "fast": (4, 90371, 32, 4, 24),
    "adaptive": (4, 90371, 32, 4, 24),
    "precise": (4, 312907, 128, 8, 24),
    "independent": (4, 194226, 512, 8, 48),
    "fixed": (4, following_seed(90371, 32), 217, 4, 24),
    "same_grid": (4, 194226, 512, 8, 24),
}


def repeats(ids, modes):
    # Alternate the execution order. Fixed uses the same streams as the
    # confirmation, while fast reproduces the pilot exactly.
    for i in ids:
        seed = 410700 + i
        for mode in (modes if i % 2 else modes[::-1]):
            base = "adaptive" if mode == "reserve" else mode
            workers, _, n, warmup, bins = CONFIG[base]
            initial = (
                following_seed(seed, CONFIG["adaptive"][2]) if mode == "fixed" else seed
            )
            yield f"{mode}-{i:02}", (workers, initial, n, warmup, bins)


# First evaluate the original policy, then a reserve on the same seeds.
# Test all four together on new seeds after fixing both targets.
CONFIG.update(repeats(EXPLORATORY, ("fast", "adaptive", "fixed")))
CONFIG.update(repeats(EXPLORATORY, ("reserve",)))
CONFIG.update(repeats(HELD_OUT, ("fast", "adaptive", "reserve", "fixed")))

TARGET, MINIMUM, MAXIMUM = 0.1, 32, 512
GOALS = {"adaptive": TARGET, "reserve": 0.08}
COMMON = "profile,health,wounds,dps,gain_pct,wounds_dps,ticks_per_s,weight_per_s,uptime,execute_per_s,rb_per_s,rampage_per_s,lightning_dps,avatar_uptime,power_per_s"
PILOT = "pilot_seed,pilot_groups,pilot_gain_pct,pilot_se_pp,target_se_pp,minimum,maximum,met"
HEADERS = {
    "matrix": COMMON + ",states,links,residual",
    "samples": COMMON
    + ",carry_per_s,se,wounds_se,execute_se,rb_se,rampage_se,gain_se_pp,unpaired_se_pp,steps,seed,groups,warmup,blocks,bins,"
    + PILOT,
    "limits": "profile,health,error",
}
KEY = ["series", "profile", "health"]
PERF = [*KEY, "workers", *PARAMS, "sha256"]


def cases():
    for series, (_, _, _, _, bins) in CONFIG.items():
        for profile in ("lattice", "compact", "extended"):
            if "-" in series and profile != "extended":
                continue
            if bins and profile == "lattice":
                continue
            for health in ("100", "15"):
                yield series, profile, health


def command(case, binary):
    series, profile, health = case
    args = [binary, profile, health]
    if series == "matrix":
        return args + ["matrix"]
    workers, seed, n, warmup, bins = CONFIG[series]
    goal = GOALS.get(series.partition("-")[0])
    args.append("adaptive" if goal else "sample")
    args.extend(map(str, (workers, seed, n, warmup, 64, bins)))
    if goal:
        args.extend(map(str, (goal, MINIMUM, MAXIMUM)))
    return args


def table(case):
    if case[0] == "matrix":
        return "limits" if case[1] == "extended" else "matrix"
    return "samples"


def require(condition, case):
    if not condition:
        raise ValueError(f"invalid Storm/Wounds control {case}")


def save(folder, execute):
    folder.mkdir()
    tables = {name: ["series," + header] for name, header in HEADERS.items()}
    with (folder / "measurements.csv").open("x", newline="") as f:
        writer = csv.DictWriter(f, PERF, lineterminator="\n")
        writer.writeheader()
        for case in cases():
            data, perf = execute(case)
            header, *rows = data.decode().splitlines()
            name = table(case)
            require(header == HEADERS[name], case)
            tables[name].extend(case[0] + "," + row for row in rows)
            writer.writerow(
                dict(
                    zip(KEY, case),
                    workers=CONFIG[case[0]][0],
                    **perf,
                    sha256=sha256(data).hexdigest(),
                )
            )
    for name, lines in tables.items():
        (folder / f"{name}.csv").write_text("\n".join(lines) + "\n")


def records(folder, name, header):
    with (folder / f"{name}.csv").open() as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == header, name)
        for row in reader:
            require(None not in row and None not in row.values(), name)
            yield tuple(row[k] for k in KEY), row


def check_pilot(case, row, fast):
    _, seed, n, _, _ = CONFIG[case[0]]
    se = float(fast["gain_se_pp"])
    goal = GOALS[case[0].partition("-")[0]]
    count = min(MAXIMUM, max(MINIMUM, ceil(n * (se / goal) ** 2)))
    expected_seed = following_seed(seed, n)
    require((int(row["seed"]), int(row["groups"])) == (expected_seed, count), case)
    require((int(row["pilot_seed"]), int(row["pilot_groups"])) == (seed, n), case)
    require(
        (row["pilot_gain_pct"], row["pilot_se_pp"])
        == (fast["gain_pct"], fast["gain_se_pp"]),
        case,
    )
    require(
        (float(row["target_se_pp"]), int(row["minimum"]), int(row["maximum"]))
        == (goal, MINIMUM, MAXIMUM),
        case,
    )


def check(folder):
    grouped = {case: [] for case in cases()}
    for key, header in HEADERS.items():
        for case, row in records(folder, key, ["series", *header.split(",")]):
            require(case in grouped and table(case) == key, case)
            del row["series"]
            grouped[case].append(row)
    perf = {}
    for case, data in records(folder, "measurements", PERF):
        require(case in grouped and case not in perf, case)
        perf[case] = data
    require(perf.keys() == grouped.keys(), "measurements")
    for case, rows in grouped.items():
        series, profile, health = case
        timing = perf[case]
        workers, seed, n, warmup, bins = CONFIG[series]
        require(int(timing["workers"]) == workers, case)
        for k in PARAMS:
            v = float(timing[k])
            require(isfinite(v) and (v >= 0 if k == "sys_s" else v > 0), case)
        name = table(case)
        raw = "\n".join([HEADERS[name], *(",".join(r.values()) for r in rows)]) + "\n"
        require(sha256(raw.encode()).hexdigest() == timing["sha256"], case)
        if name == "limits":
            require(len(rows) == 1 and rows[0]["error"] == "TooManyStates", case)
            continue
        require([r["wounds"] for r in rows] == ["0", "1"], case)
        if series == "serial":
            require(rows == grouped["coarse", profile, health], case)
        base = float(rows[0]["dps"])
        require(base > 0, case)
        eligible = health == "15" or profile == "extended"
        for i, row in enumerate(rows):
            x = {
                k: float(v)
                for k, v in row.items()
                if k != "profile" and k not in PILOT.split(",")
            }
            require(all(map(isfinite, x.values())), case)
            require(
                isclose(100 * (x["dps"] / base - 1), x["gain_pct"], abs_tol=1e-10), case
            )
            require(
                0 < x["lightning_dps"] < x["dps"]
                and 0 < x["avatar_uptime"] < 1
                and x["power_per_s"] > 0,
                case,
            )
            require(
                (
                    x["execute_per_s"] > 0
                    if eligible
                    else x["execute_per_s"] == 0 and x["gain_pct"] == 0
                ),
                case,
            )
            require(0 <= x["uptime"] <= 1, case)
            for k in ("wounds_dps", "ticks_per_s", "weight_per_s", "uptime"):
                require((x[k] > 0 if i and eligible else x[k] == 0), case)
            require(
                isclose(
                    x["weight_per_s"] + x.get("carry_per_s", 0),
                    6 * i * x["execute_per_s"],
                    abs_tol=1e-8,
                ),
                case,
            )
            if name == "matrix":
                require(
                    0 < x["states"] <= x["links"] and 0 <= x["residual"] < 1e-8, case
                )
                continue
            require(all(x[k] >= 0 for k in x if k.endswith(("_se", "se_pp"))), case)
            require(
                x["steps"] > 0
                and x["se"] > 0
                and (x["warmup"], x["blocks"], x["bins"]) == (warmup, 64, bins),
                case,
            )
            mode = series.partition("-")[0]
            if mode in GOALS:
                fast = series.replace(mode, "fast")
                check_pilot(case, row, grouped[fast, profile, health][1])
                met = float(rows[1]["gain_se_pp"]) <= GOALS[mode]
                require(row["met"] == str(met).lower(), case)
            else:
                require((int(row["seed"]), x["groups"]) == (seed, n), case)
                require(not any(row[k] for k in PILOT.split(",")), case)
    return grouped, perf


def repeat_metrics(grouped, perf, mode, repeats, ref="independent"):
    runs = [
        [(f"{mode}-{i:02}", "extended", hp) for hp in ("100", "15")] for i in repeats
    ]
    cases = [case for run in runs for case in run]

    def passes(case):
        return float(grouped[case][1]["gain_se_pp"]) <= TARGET

    gaps = [
        abs(
            float(grouped[case][1]["gain_pct"])
            - float(grouped[ref, "extended", case[2]][1]["gain_pct"])
        )
        for case in cases
    ]

    def seconds(run, *fields):
        return sum(float(perf[case][k]) for case in run for k in fields)

    return dict(
        passed=sum(map(passes, cases)),
        both=sum(all(map(passes, run)) for run in runs),
        mae_pp=mean(gaps),
        maximum_pp=max(gaps),
        median_s=median(seconds(run, "wall_s") for run in runs),
        median_cpu_s=median(seconds(run, "user_s", "sys_s") for run in runs),
        peak_kib=max(int(perf[c]["max_rss_kib"]) for c in cases),
    )


def summary(folder):
    grouped, perf = check(folder)
    for case, rows in grouped.items():
        series, profile, hp = case
        if "-" in series or table(case) == "limits":
            continue
        r = rows[1]
        indirect = float(r["dps"]) - float(rows[0]["dps"]) - float(r["wounds_dps"])
        ref = "same_grid" if CONFIG[series][-1] else "matrix"
        ref_rows = grouped[ref, profile, hp]
        gap = (
            "n/a"
            if len(ref_rows) < 2
            else f"{float(r['gain_pct'])-float(ref_rows[1]['gain_pct']):+.4f}"
        )
        print(
            *case,
            "gain",
            round(float(r["gain_pct"]), 4),
            "SE",
            round(float(r.get("gain_se_pp", 0)), 4),
            "other DPS",
            round(indirect, 2),
            "delta vs",
            ref,
            gap,
            "wall",
            round(float(perf[case]["wall_s"]), 4),
        )

    for cohort in (EXPLORATORY, HELD_OUT):
        for mode in ("fast", "adaptive", "fixed", "reserve"):
            print(cohort, mode, repeat_metrics(grouped, perf, mode, cohort))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, metavar="BINARY")
    mode.add_argument("--check", action="store_true")
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    if args.run:
        save(args.folder, lambda case: measure(command(case, args.run.resolve())))
    summary(args.folder)
