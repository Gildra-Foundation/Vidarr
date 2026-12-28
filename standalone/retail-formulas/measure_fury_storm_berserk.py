"""Measure cumulative Rampaging Berserker ranks or verify frozen Rust output offline."""

import argparse
import csv
from hashlib import sha256
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import mean, median

from measure_hybrid_scaling import PARAMS, measure
from measure_fury_storm_anger import META
from measure_fury_storm_reck import HP, PROFILES
from measure_fury_storm_wounds import following_seed

# Workers, initial seed, groups, warmup, weapon phase bins. Matrices and
# the two lattice controls share the five-point rage grid and uniform phase.
FAST = (4, 720429, 32, 4, 24)
CONFIG = {
    "matrix": (1, 0, 0, 0, 0),
    "coarse": (*FAST[:-1], 0),
    "control": (4, 832147, 256, 8, 0),
    "serial": (1, *FAST[1:]),
    "fast": FAST,
    "adaptive": FAST,
    "independent": (4, 971532, 512, 8, 48),
}
COMMON = (
    "profile,health,rank,status,dps,gain_pct,reck_per_s,reck_uptime,avatar_uptime,overlap,"
    "grant_per_s,overflow_per_s,generated,refunded,spent,wasted,power_per_s,lightning_dps,"
    "lightning_per_s,sudden_per_s,execute_per_s,wounds_dps,wounds_ticks_per_s,wounds_weight_per_s,"
    "bath_per_s,bath_direct,bath_bleed,bath_ticks_per_s,crush_per_s,crush_dps,"
    "anger_reduction_per_s,anger_excess_per_s,rampage_per_s,rampage_reck_per_s,"
    "berserk_mean_stacks,berserk_uptime,berserk_granted_per_s,berserk_manual_per_s"
)
COLUMNS = {
    "matrix": COMMON + ",states,links,residual",
    "samples": COMMON + ",berserk_carry_per_s,bath_carry_per_s,wounds_carry_per_s,"
    "se,bath_bleed_se,wounds_se,gain_se_pp,steps,seed,groups,warmup,cycles,bins",
}


def cases():
    for series in CONFIG:
        if series in ("matrix", "coarse", "control"):
            profiles = PROFILES[:1]
        elif series == "serial":
            profiles = PROFILES[-1:]
        else:
            profiles = PROFILES[1:]
        for profile in profiles:
            for hp in HP:
                yield series, profile, hp


def command(binary, series, profile, hp):
    if series == "matrix":
        return [binary, profile, hp, "matrix"]
    workers, seed, groups, warmup, bins = CONFIG[series]
    return [
        binary,
        profile,
        hp,
        "adaptive" if series == "adaptive" else "sample",
        *map(str, (workers, seed, groups, warmup, 64, bins)),
    ]


def table(series):
    return "matrix" if series == "matrix" else "samples"


def require(condition, detail):
    if not condition:
        raise ValueError(f"invalid Berserker control {detail}")


def run(binary, folder):
    folder.mkdir()
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.DictWriter(out, META, lineterminator="\n")
        writer.writeheader()
        for name, h in COLUMNS.items():
            (folder / f"{name}.csv").write_text(f"series,{h}\n")
        for key in cases():
            series, profile, hp = key
            data, perf = measure(command(binary.resolve(), *key))
            h, *lines = data.decode().splitlines()
            name = table(series)
            require(h == COLUMNS[name] and len(lines) == 5, key)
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
            print(*key, perf["wall_s"], perf["max_rss_kib"], flush=True)


def check_rows(key, rows, results):
    series, profile, hp = key
    matrix = series == "matrix"
    require([r["rank"] for r in rows] == list("01234"), key)
    if series == "serial":
        require(rows == results["fast", profile, hp], key)
    _, seed, groups, warmup, bins = CONFIG[series]
    if series == "adaptive":
        pilot = max(float(row["gain_se_pp"]) for row in results["fast", profile, hp])
        seed = following_seed(seed, groups)
        groups = max(32, min(512, ceil(groups * (pilot / 0.08) ** 2)))
    for rank, row in enumerate(rows):
        label = (*key, rank)
        if row["status"] != "ok":
            require(
                matrix
                and rank > 0
                and row["status"] in ("TooManyStates", "NonUniqueOrIllConditioned"),
                label,
            )
            require(not any(list(row.values())[4:]), label)
            print("unresolved", *label, row["status"])
            continue
        x = {
            k: float(v)
            for k, v in row.items()
            if k not in ("profile", "health", "rank", "status")
        }
        for k, v in x.items():
            require(
                isfinite(v)
                and (v >= 0 or k == "gain_pct" or k.endswith("_carry_per_s")),
                (label, k),
            )

        def close(a, b):
            require(isclose(a, b, abs_tol=1e-8), (label, a, b))

        require(x["dps"] > 0, label)
        close(x["gain_pct"], 100 * (x["dps"] / float(rows[0]["dps"]) - 1))
        reck = x["reck_per_s"]
        duration = 18 if rank == 4 else 12
        require(1 / 90 < reck < 1 / duration, label)
        close(x["reck_uptime"], duration * reck)
        close(x["grant_per_s"], 50 * reck)
        require(
            x["overflow_per_s"] <= min(x["grant_per_s"], x["wasted"]) + 1e-10, label
        )
        require(0 < x["overlap"] < min(x["reck_uptime"], x["avatar_uptime"]), label)
        # With Improved Execute the only spender in all four controls is
        # Rampage. The two middle points discount only casts under Recklessness.
        casts = x["rampage_per_s"]
        inside = x["rampage_reck_per_s"]
        require(casts > 0 and inside <= casts + 1e-8, label)
        close(x["spent"], 80 * casts - (0, 0, 15, 30, 30)[rank] * inside)
        close(x["refunded"], 0 if profile == "lattice" else 0.02 * x["spent"])
        close(x["anger_reduction_per_s"], x["spent"] / 20)
        close(90 * reck, 1 + x["anger_reduction_per_s"] - x["anger_excess_per_s"])
        # A manual packet can suppress one delayed grant via the shared ICD.
        grants = x["berserk_granted_per_s"]
        manual = x["berserk_manual_per_s"]
        close(manual, 3 * reck if rank == 4 else 0)
        stacks = x["berserk_mean_stacks"]
        up = x["berserk_uptime"]
        close(stacks + x.get("berserk_carry_per_s", 0), 8 * grants)
        if rank == 0:
            require(grants == stacks == up == 0, label)
        else:
            require(0 < up <= 1 and up - 1e-8 <= stacks <= 10 * up + 1e-8, label)
            suppressed = casts + manual - grants
            require(
                -1e-8 <= suppressed <= (min(inside, reck) if rank == 4 else 0) + 1e-8,
                label,
            )
        if rank == 1:
            # The first point affects damage only. A shared stream must
            # preserve the resource, cooldown, proc and action frequencies.
            for field in (
                "generated",
                "spent",
                "reck_per_s",
                "rampage_per_s",
                "execute_per_s",
                "lightning_per_s",
                "power_per_s",
                "bath_per_s",
            ):
                close(x[field], float(rows[0][field]))
            require(x["dps"] > float(rows[0]["dps"]), label)
            if not matrix:
                require(row["steps"] == rows[0]["steps"], label)
        require(
            min(
                x[k]
                for k in (
                    "power_per_s",
                    "lightning_dps",
                    "lightning_per_s",
                    "bath_bleed",
                    "bath_direct",
                    "bath_per_s",
                    "crush_dps",
                    "crush_per_s",
                )
            )
            > 0,
            label,
        )
        close(x["bath_ticks_per_s"] + x.get("bath_carry_per_s", 0), 2 * x["bath_per_s"])
        procs = profile in ("proc", "extended")
        wounds = profile == "extended"
        require(
            (x["sudden_per_s"] > 0) == procs
            and (x["execute_per_s"] > 0) == (procs or hp == "15"),
            label,
        )
        require(
            (x["wounds_dps"] > 0) == wounds and (x["wounds_ticks_per_s"] > 0) == wounds,
            label,
        )
        close(
            x["wounds_weight_per_s"] + x.get("wounds_carry_per_s", 0),
            6 * x["execute_per_s"] if wounds else 0,
        )
        if matrix:
            require(0 < x["states"] <= x["links"] and x["residual"] < 1e-9, label)
            close(x["generated"] + x["refunded"], x["spent"] + x["wasted"])
        else:
            require(
                (int(row["seed"]), x["groups"], x["warmup"], x["cycles"], x["bins"])
                == (seed, groups, warmup, 64, bins),
                label,
            )
            require(
                x["steps"] > groups * (warmup + 64)
                and x["se"] > 0
                and (x["gain_se_pp"] > 0) == (rank > 0),
                label,
            )


def records(folder, name, header):
    with (folder / f"{name}.csv").open() as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames == header, name)
        for row in reader:
            require(None not in row and None not in row.values(), name)
            yield (row["series"], row["profile"], row["health"]), row


REPEAT_HEADER = ["binary", "repeat", "workers", "health", *PARAMS, "sha256"]


def schedule():
    for workers in (1, 4):
        for repeat in range(5):
            for j, hp in enumerate(HP):
                order = ("before", "after")
                if (repeat + j) % 2:
                    order = order[::-1]
                for label in order:
                    yield label, repeat + 1, workers, hp


def compare(before, after, output):
    binaries = {"before": before.resolve(), "after": after.resolve()}
    with output.open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(REPEAT_HEADER)
        expected = {}
        for label, i, workers, hp in schedule():
            mode = "serial" if workers == 1 else "fast"
            data, perf = measure(command(binaries[label], mode, "extended", hp))
            require(expected.setdefault(hp, data) == data, (label, i, workers, hp))
            writer.writerow(
                [
                    label,
                    i,
                    workers,
                    hp,
                    *(perf[k] for k in PARAMS),
                    sha256(data).hexdigest(),
                ]
            )
            out.flush()


def check_repeats(path, costs):
    groups = {}
    with path.open() as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames == REPEAT_HEADER, path)
        for key, row in zip(schedule(), reader, strict=True):
            label, repeat, workers, hp = key
            require(None not in row and None not in row.values(), key)
            require([row[k] for k in REPEAT_HEADER[:4]] == list(map(str, key)), key)
            require(row["sha256"] == costs["fast", "extended", hp]["sha256"], key)
            wall, user, system, rss = (float(row[k]) for k in PARAMS)
            require(
                all(isfinite(v) and v >= 0 for v in (wall, user, system, rss))
                and min(wall, user + system, rss) > 0,
                key,
            )
            groups.setdefault((workers, label), []).append((wall, user + system, rss))
    for key, records in groups.items():
        wall, cpu, rss = zip(*records)
        print(*key, "median wall/CPU", median(wall), median(cpu), "peak KiB", max(rss))


def check(folder, repeats=None):
    results = {key: [] for key in cases()}
    costs = {}
    for name, h in COLUMNS.items():
        for key, row in records(folder, name, ["series", *h.split(",")]):
            require(key in results and table(key[0]) == name, key)
            del row["series"]
            results[key].append(row)
    for key, cost in records(folder, "measurements", META):
        require(key in results and key not in costs, key)
        costs[key] = cost
        require(int(cost["workers"]) == CONFIG[key[0]][0], key)
        require(float(cost["user_s"]) + float(cost["sys_s"]) > 0, key)
        for col in PARAMS:
            value = float(cost[col])
            require(
                isfinite(value)
                and (value > 0 if col in ("wall_s", "max_rss_kib") else value >= 0),
                key,
            )
        h = COLUMNS[table(key[0])]
        data = "\n".join([h, *(",".join(row.values()) for row in results[key])]) + "\n"
        require(sha256(data.encode()).hexdigest() == cost["sha256"], key)
        check_rows(key, results[key], results)
    require(costs.keys() == results.keys(), "missing controls")
    print(len(costs), "processes verified")
    if repeats:
        check_repeats(repeats, costs)
    for series, ref, profiles in [
        ("coarse", "matrix", PROFILES[:1]),
        ("control", "matrix", PROFILES[:1]),
        ("fast", "independent", PROFILES[1:]),
        ("adaptive", "independent", PROFILES[1:]),
    ]:
        gains = []
        damage = []
        for profile in profiles:
            for hp in HP:
                a, b = (results[s, profile, hp] for s in [series, ref])
                for i, (r, q) in enumerate(zip(a, b)):
                    if q["status"] != "ok":
                        continue
                    damage.append(abs(100 * (float(r["dps"]) / float(q["dps"]) - 1)))
                    if i:
                        gains.append(abs(float(r["gain_pct"]) - float(q["gain_pct"])))
        print(
            series,
            ref,
            len(damage),
            "DPS diff % mean/max",
            mean(damage),
            max(damage),
            len(gains),
            "gain diff pp mean/max",
            (mean(gains), max(gains)) if gains else "unavailable",
        )
    ses = [
        float(r["gain_se_pp"])
        for (series, _, _), rows in results.items()
        if series == "adaptive"
        for r in rows[1:]
    ]
    print(
        "adaptive gain SE pp max",
        max(ses),
        "met 0.08 pp",
        sum(se <= 0.08 for se in ses),
        "of",
        len(ses),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", nargs=2, type=Path, metavar=("BINARY", "FOLDER"))
    action.add_argument("--check", type=Path, metavar="FOLDER")
    action.add_argument(
        "--compare", nargs=3, type=Path, metavar=("BEFORE", "AFTER", "CSV")
    )
    parser.add_argument(
        "--repeats",
        type=Path,
        help="verify interleaved comparison against frozen samples",
    )
    args = parser.parse_args()
    if args.compare:
        if args.repeats:
            parser.error("--repeats needs --check or --run")
        compare(*args.compare)
    else:
        if args.run:
            run(*args.run)
        check(args.check or args.run[1], args.repeats)
