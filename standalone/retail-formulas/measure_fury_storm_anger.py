"""Measure Anger Management inside the Thane rotation or verify a frozen run."""

import argparse
import csv
from hashlib import sha256
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import mean

from measure_hybrid_scaling import PARAMS, measure
from measure_fury_storm_reck import COMMON, HEADERS, HP, PROFILES
from measure_fury_storm_wounds import following_seed

# Workers, initial seed, groups, warmup, weapon phase bins. Each group
# measures 64 complete renewals, including overshoot to the next decision.
CONFIG = {
    "matrix": (1, 0, 0, 0, 0),
    "coarse": (4, 623018, 32, 4, 0),
    "control": (4, 927012, 256, 8, 0),
    "serial": (1, 623018, 32, 4, 24),
    "fast": (4, 623018, 32, 4, 24),
    "adaptive": (4, 623018, 32, 4, 24),
    "same_grid": (4, 270513, 512, 8, 24),
    "independent": (4, 270513, 512, 8, 48),
}
META = ["series", "profile", "health", "workers", *PARAMS, "sha256"]
COLUMNS = {
    name: h.replace(COMMON, COMMON + ",anger_reduction_per_s,anger_excess_per_s")
    for name, h in HEADERS.items()
}


def cases():
    for series in CONFIG:
        profiles = {
            "matrix": PROFILES,
            "coarse": PROFILES,
            "control": PROFILES[:1],
            "serial": PROFILES[-1:],
            "same_grid": PROFILES[-1:],
        }.get(series, PROFILES[1:])
        for profile in profiles:
            for hp in HP:
                yield series, profile, hp


def command(binary, series, profile, hp):
    if series == "matrix":
        return [
            binary,
            "--anger" if profile == "lattice" else "--anger-only",
            profile,
            hp,
            "matrix",
        ]
    workers, seed, groups, warmup, bins = CONFIG[series]
    return [
        binary,
        "--anger",
        profile,
        hp,
        "adaptive" if series == "adaptive" else "sample",
        *map(str, (workers, seed, groups, warmup, 64, bins)),
    ]


def run(binary, folder):
    folder.mkdir()
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.DictWriter(out, META, lineterminator="\n")
        writer.writeheader()
        for name, h in COLUMNS.items():
            (folder / f"{name}.csv").write_text(f"series,{h}\n")
        for series, profile, hp in cases():
            data, perf = measure(command(binary.resolve(), series, profile, hp))
            h, *lines = data.decode().splitlines()
            name = next(k for k, v in COLUMNS.items() if h == v)
            with (folder / f"{name}.csv").open("a") as f:
                for line in lines:
                    print(series, line, sep=",", file=f)
            writer.writerow(
                dict(
                    series=series,
                    profile=profile,
                    health=hp,
                    workers=CONFIG[series][0],
                    **perf,
                    sha256=sha256(data).hexdigest(),
                )
            )
            out.flush()
            print(
                series,
                profile,
                hp,
                name,
                perf["wall_s"],
                perf["max_rss_kib"],
                flush=True,
            )


def require(valid, key):
    if not valid:
        raise ValueError(f"invalid Anger Management control {key}")


def check_rows(key, rows, results):
    series, profile, hp = key
    _, seed, groups, warmup, bins = CONFIG[series]
    matrix = series == "matrix"
    if matrix and profile != "lattice":
        require(len(rows) == 1 and rows[0]["variant"] == "anger", key)
        if "error" in rows[0]:
            expected = (
                "UnsupportedTalent(136451)"
                if profile == "extended"
                else "Chain(TooManyStates)"
            )
            require(rows[0]["error"] == expected, key)
            return
        raise ValueError(f"unexpected matrix solution for {key}")
    else:
        require([r["variant"] for r in rows] == ["abandon", "anger"], key)
    if series == "serial":
        require(rows == results["fast", profile, hp], key)
    if series == "adaptive":
        pilot = float(results["fast", profile, hp][1]["gain_se_pp"])
        seed = following_seed(seed, groups)
        groups = max(32, min(512, ceil(groups * (pilot / 0.08) ** 2)))
    base = float(rows[0]["dps"])
    for row in rows:
        am = row["variant"] == "anger"
        x = {
            k: float(v)
            for k, v in row.items()
            if k not in ("variant", "profile", "health")
        }
        require(all(map(isfinite, x.values())), key)
        for column, value in x.items():
            if column not in ("gain_pct", "wounds_carry_per_s", "bath_carry_per_s"):
                require(value >= 0, (key, column))

        def close(a, b):
            require(isclose(a, b, abs_tol=1e-8), (key, a, b))

        require(x["dps"] > 0 and x["reck_per_s"] > 0, key)
        close(x["gain_pct"], 100 * (x["dps"] / base - 1))
        period = 1 / x["reck_per_s"]
        reduction = x["anger_reduction_per_s"]
        excess = x["anger_excess_per_s"]
        if am:
            require(12 < period < 90 and 0 < excess < reduction, key)
            close(90 * x["reck_per_s"], 1 + reduction - excess)
            # Every spend in these controls awards a whole number of milliseconds.
            close(reduction, x["spent"] / 20)
        else:
            require(90 <= period < 93 and reduction == excess == 0, key)
        close(x["reck_uptime"], 12 * x["reck_per_s"])
        close(x["grant_per_s"], 50 * x["reck_per_s"])
        require(
            0 <= x["overflow_per_s"] <= min(x["grant_per_s"], x["wasted"]) + 1e-10, key
        )
        require(0 < x["overlap"] < min(x["reck_uptime"], x["avatar_uptime"]), key)
        require(
            min(
                x[k]
                for k in (
                    "power_per_s",
                    "lightning_dps",
                    "bath_bleed",
                    "bath_direct",
                    "bath_per_s",
                    "crush_dps",
                    "crush_per_s",
                )
            )
            > 0,
            key,
        )
        close(x["bath_ticks_per_s"] + x.get("bath_carry_per_s", 0), 2 * x["bath_per_s"])
        wounds = profile == "extended"
        procs = profile in ("proc", "extended")
        require(
            (x["sudden_per_s"] > 0) == procs
            and (x["execute_per_s"] > 0) == (procs or hp == "15"),
            key,
        )
        require((x["wounds_dps"] > 0) == wounds, key)
        close(
            x["wounds_weight_per_s"] + x.get("wounds_carry_per_s", 0),
            6 * x["execute_per_s"] if wounds else 0,
        )
        if matrix:
            require(0 < x["states"] <= x["links"] and 0 <= x["residual"] < 1e-9, key)
            close(x["generated"] + x["refunded"], x["spent"] + x["wasted"])
        else:
            require(
                (int(row["seed"]), x["groups"], x["warmup"], x["cycles"], x["bins"])
                == (seed, groups, warmup, 64, bins),
                key,
            )
            require(
                x["steps"] > groups * (warmup + 64)
                and x["se"] > 0
                and (x["gain_se_pp"] > 0) == am,
                key,
            )


def records(folder, name, header):
    with (folder / f"{name}.csv").open() as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames == header, name)
        for row in reader:
            require(None not in row and None not in row.values(), name)
            yield (row["series"], row["profile"], row["health"]), row


def check(folder):
    results = {key: [] for key in cases()}
    types = {}
    costs = {}
    for name, h in COLUMNS.items():
        for key, row in records(folder, name, ["series", *h.split(",")]):
            require(key in results and types.setdefault(key, name) == name, key)
            require((key[0] == "matrix") == (name != "samples"), key)
            del row["series"]
            results[key].append(row)
    for key, cost in records(folder, "measurements", META):
        require(key in types and key not in costs, key)
        require(float(cost["user_s"]) + float(cost["sys_s"]) > 0, key)
        costs[key] = cost
        require(int(cost["workers"]) == CONFIG[key[0]][0], key)
        for col in PARAMS:
            value = float(cost[col])
            require(
                isfinite(value)
                and (value > 0 if col in ("wall_s", "max_rss_kib") else value >= 0),
                key,
            )
        h = COLUMNS[types[key]]
        data = "\n".join([h, *(",".join(row.values()) for row in results[key])]) + "\n"
        require(sha256(data.encode()).hexdigest() == cost["sha256"], key)
        check_rows(key, results[key], results)
    require(costs.keys() == results.keys(), "missing controls")
    print(len(costs), "processes verified")
    for series, ref, profiles in [
        ("coarse", "matrix", PROFILES[:1]),
        ("control", "matrix", PROFILES[:1]),
        ("fast", "independent", PROFILES[1:]),
        ("adaptive", "independent", PROFILES[1:]),
        ("same_grid", "independent", PROFILES[-1:]),
    ]:
        gains = []
        damage = []
        for profile in profiles:
            for hp in HP:
                a, b = (results[s, profile, hp] for s in [series, ref])
                gains.append(abs(float(a[1]["gain_pct"]) - float(b[1]["gain_pct"])))
                damage.extend(
                    abs(100 * (float(r["dps"]) / float(q["dps"]) - 1))
                    for r, q in zip(a, b)
                )
        print(
            series,
            ref,
            "DPS diff % mean/max",
            mean(damage),
            max(damage),
            "gain diff pp mean/max",
            mean(gains),
            max(gains),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", nargs=2, type=Path, metavar=("BINARY", "FOLDER"))
    action.add_argument("--check", type=Path, metavar="FOLDER")
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.check or args.run[1])
