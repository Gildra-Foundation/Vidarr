"""Paired Odyn's Fury controls for Elkardia. --check only reads saved CSVs."""

import argparse
import csv
from hashlib import sha256
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import mean

# Use the same seed ranges, grids, cases and batch budgets as the prior
# Berserker controls. Fixed budgets allow direct baseline comparisons.
# Adaptive group counts depend on the paired gain and can differ.
from measure_fury_storm_berserk import CONFIG, cases, command, records, table
from measure_fury_storm_anger import META
from measure_fury_storm_wounds import following_seed
from measure_hybrid_scaling import PARAMS, measure

COMMON = (
    "profile,health,odyn,entries,status,dps,gain_pct,odyn_per_s,odyn_direct,odyn_dot,"
    "odyn_ticks_per_s,odyn_rage_per_s,generated,refunded,spent,wasted,"
    "reck_per_s,reck_uptime,avatar_uptime,overlap,anger_reduction_per_s,anger_excess_per_s,"
    "berserk_mean_stacks,berserk_granted_per_s,rampage_reck_per_s,rampage_per_s,"
    "power_per_s,lightning_per_s,lightning_dps,sudden_per_s,execute_per_s,raging_blow_per_s,"
    "bath_per_s,bath_bleed,bath_ticks_per_s,wounds_dps,wounds_weight_per_s"
)
COLUMNS = {
    "matrix": COMMON + ",states,links,residual",
    "samples": COMMON
    + ",odyn_carry_per_s,odyn_cooldown_carry_per_s,berserk_carry_per_s,bath_carry_per_s,"
    "wounds_carry_per_s,se,gain_se_pp,steps,seed,groups,warmup,cycles,bins",
}
BASE = {"lattice": 5, "compact": 65, "proc": 68, "extended": 69}


def require(condition, detail):
    if not condition:
        raise ValueError(f"invalid Odyn control {detail}")


def run(binary, folder):
    folder.mkdir()
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.DictWriter(out, META, lineterminator="\n")
        writer.writeheader()
        for name, header in COLUMNS.items():
            (folder / f"{name}.csv").write_text(f"series,{header}\n")
        for key in cases():
            series, profile, hp = key
            data, perf = measure(command(binary.resolve(), *key))
            header, *lines = data.decode().splitlines()
            name = table(series)
            require(header == COLUMNS[name] and len(lines) == 2, key)
            with (folder / f"{name}.csv").open("a") as f:
                for line in lines:
                    print(series, line, sep=",", file=f)
            writer.writerow(
                dict(
                    zip(META[:4], (*key, CONFIG[series][0])),
                    **perf,
                    sha256=sha256(data).hexdigest(),
                )
            )
            out.flush()
            print(series, profile, hp, perf["wall_s"], perf["max_rss_kib"], flush=True)


def check_pair(key, results):
    series, profile, hp = key
    lattice = profile == "lattice"
    rows = results[key]
    require([r["odyn"] for r in rows] == ["0", "1"], key)
    if series == "serial":
        require(rows == results["fast", profile, hp], key)
    _, seed, groups, warmup, bins = CONFIG[series]
    if series == "adaptive":
        pilot = float(results["fast", profile, hp][1]["gain_se_pp"])
        seed = following_seed(seed, groups)
        factor = pilot / 0.08
        groups = max(32, min(512, ceil(groups * factor * factor)))
    for i, row in enumerate(rows):
        label = (*key, i)
        require(int(row["entries"]) == BASE[profile] + i, label)
        if row["status"] != "ok":
            require(
                series == "matrix"
                and i == 1
                and row["status"] in ("TooManyStates", "NonUniqueOrIllConditioned"),
                label,
            )
            require(not any(list(row.values())[5:]), label)
            print("unresolved", *label, row["status"])
            continue
        x = {k: float(v) for k, v in list(row.items())[5:]}
        for k, v in x.items():
            require(
                isfinite(v)
                and (v >= 0 or k == "gain_pct" or k.endswith("_carry_per_s")),
                (label, k),
            )

        def close(a, b):
            require(isclose(a, b, abs_tol=1e-8), (label, a, b))

        require(x["dps"] > 0 and 0 < x["avatar_uptime"] <= 1, label)
        close(x["gain_pct"], 100 * (x["dps"] / float(rows[0]["dps"]) - 1))
        casts = x["odyn_per_s"]
        ticks = x["odyn_ticks_per_s"]
        grant = x["odyn_rage_per_s"]
        close(ticks + x.get("odyn_carry_per_s", 0), 4 * casts)
        if i:
            # The stationary product has zero boundary carry. For a finite
            # sample, only the portion of a cooldown inside the measured
            # window counts toward its occupied time.
            occupied = 45 * casts - x.get("odyn_cooldown_carry_per_s", 0)
            require(0 < occupied <= 1 + 1e-8 and casts > 0 and ticks > 0, label)
            require(
                20 * casts - 1e-8 <= grant <= 30 * casts + 1e-8
                and grant <= x["generated"],
                label,
            )
            require(
                min(x["odyn_direct"], x["odyn_dot"]) > 0
                and x["odyn_direct"] + x["odyn_dot"] < x["dps"],
                label,
            )
            if lattice:
                close(grant, 20 * casts)
        else:
            require(all(v == 0 for k, v in x.items() if k.startswith("odyn_")), label)

        # The Execute talent in the three extended controls removes its
        # cost. The lattice has no such talent and no Rampage refund.
        reck = x["reck_per_s"]
        close(x["reck_uptime"], 18 * reck)
        close(
            8 * x["berserk_granted_per_s"],
            x["berserk_mean_stacks"] + x.get("berserk_carry_per_s", 0),
        )
        close(2 * x["bath_per_s"], x["bath_ticks_per_s"] + x.get("bath_carry_per_s", 0))
        procs = profile in ("proc", "extended")
        require(
            (x["sudden_per_s"] > 0) == procs
            and (x["execute_per_s"] > 0) == (procs or hp == "15"),
            label,
        )
        require((x["wounds_dps"] > 0) == (profile == "extended"), label)
        close(
            x["wounds_weight_per_s"] + x.get("wounds_carry_per_s", 0),
            6 * x["execute_per_s"] if profile == "extended" else 0,
        )
        if lattice:
            require(
                reck
                == x["overlap"]
                == x["power_per_s"]
                == x["refunded"]
                == x["bath_per_s"]
                == x["berserk_granted_per_s"]
                == 0,
                label,
            )
        else:
            require(
                1 / 90 < reck < 1 / 18
                and 0 < x["overlap"] < min(x["reck_uptime"], x["avatar_uptime"]),
                label,
            )
            require(
                min(x["power_per_s"], x["bath_per_s"], x["berserk_mean_stacks"]) > 0,
                label,
            )
            close(x["spent"], 80 * x["rampage_per_s"] - 30 * x["rampage_reck_per_s"])
            close(x["refunded"], 0.02 * x["spent"])
            close(x["anger_reduction_per_s"], x["spent"] / 20)
            close(90 * reck, 1 + x["anger_reduction_per_s"] - x["anger_excess_per_s"])
        if series == "matrix":
            require(0 < x["states"] <= x["links"] and x["residual"] < 1e-9, label)
            close(x["generated"] + x["refunded"], x["spent"] + x["wasted"])
        else:
            require(
                tuple(
                    int(row[k]) for k in ("seed", "groups", "warmup", "cycles", "bins")
                )
                == (seed, groups, warmup, 64, bins),
                label,
            )
            require(
                int(row["steps"]) > groups * (warmup + 64)
                and x["se"] > 0
                and (x["gain_se_pp"] > 0) == bool(i),
                label,
            )


def check(folder):
    results = {key: [] for key in cases()}
    for name, h in COLUMNS.items():
        for key, row in records(folder, name, ["series", *h.split(",")]):
            require(key in results and table(key[0]) == name, key)
            del row["series"]
            results[key].append(row)
    seen = set()
    for key, cost in records(folder, "measurements", META):
        require(key in results and key not in seen, key)
        seen.add(key)
        require(int(cost["workers"]) == CONFIG[key[0]][0], key)
        wall, user, system, rss = (float(cost[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in (wall, user, system, rss))
            and min(wall, user + system, rss) > 0,
            key,
        )
        header = COLUMNS[table(key[0])]
        data = (
            "\n".join([header, *(",".join(row.values()) for row in results[key])])
            + "\n"
        )
        require(sha256(data.encode()).hexdigest() == cost["sha256"], key)
    require(seen == results.keys(), "missing controls")
    for key in results:
        check_pair(key, results)
    print(len(results), "processes verified")

    for series, reference in [
        ("coarse", "matrix"),
        ("control", "matrix"),
        ("fast", "independent"),
        ("adaptive", "independent"),
    ]:
        dps = []
        gains = []
        for (s, p, h), pair in results.items():
            if s != series:
                continue
            for i, (r, q) in enumerate(
                zip(pair, results[reference, p, h], strict=True)
            ):
                if q["status"] != "ok":
                    continue
                dps.append(abs(100 * (float(r["dps"]) / float(q["dps"]) - 1)))
                if i:
                    gains.append(abs(float(r["gain_pct"]) - float(q["gain_pct"])))
        print(
            series,
            reference,
            len(dps),
            "DPS diff % mean/max",
            mean(dps),
            max(dps),
            len(gains),
            "gain diff pp mean/max",
            (mean(gains), max(gains)) if gains else "unavailable",
        )
    ses = [
        float(r[1]["gain_se_pp"]) for (s, _, _), r in results.items() if s == "adaptive"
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
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.check or args.run[1])
