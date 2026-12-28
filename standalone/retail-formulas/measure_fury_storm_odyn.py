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


def check_pair(key, results, fixed=None):
    series, profile, hp = key
    lattice = profile == "lattice"
    rows = results[key]
    require([r["odyn"] for r in rows] == ["0", "1"], key)
    if series == "serial":
        require(rows == results["fast", profile, hp], key)
    if fixed:
        _, seed, groups, warmup, cycles, bins = fixed
    else:
        _, seed, groups, warmup, bins = CONFIG[series]
        cycles = 64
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
                == (seed, groups, warmup, cycles, bins),
                label,
            )
            require(
                int(row["steps"]) > groups * (warmup + cycles)
                and x["se"] > 0
                and (x["gain_se_pp"] > 0) == bool(i),
                label,
            )


def diagnostics(results):
    for hp in ("100", "15"):
        # Fix seed and budget. Change only the hand and bleed offsets,
        # then only the number of phase bins.
        yield ("timing", "extended", hp), ("timing", 971532, 512, 8, 64, 48)
        yield ("same_grid", "extended", hp), ("sample", 971532, 512, 8, 64, 24)
        # Keep 16,384 periods per phase, quadruple group length.
        yield ("duration", "lattice", hp), ("sample", 682931, 64, 64, 256, 0)
    # A single fresh high-budget confirmation for pairs where the observed
    # adaptive standard error missed the target. No independent result is
    # consulted to choose which builds or phases to refine.
    for (mode, profile, hp), pair in results.items():
        if mode == "adaptive" and float(pair[1]["gain_se_pp"]) > 0.08:
            yield ("confirm", profile, hp), ("sample", 452969, 512, 8, 64, 24)


def control_header(series):
    name = "timing" if series == "timing" else "odyn"
    return COLUMNS["samples"].replace(",odyn,", f",{name},")


def supplemental(binary, folder, results):
    with (folder / "control-times.csv").open("x", newline="") as out, (
        folder / "controls.csv"
    ).open("x") as rows:
        writer = csv.DictWriter(out, META, lineterminator="\n")
        writer.writeheader()
        print("series," + COLUMNS["samples"].replace(",odyn,", ",variant,"), file=rows)
        for key, settings in diagnostics(results):
            series, profile, hp = key
            mode, *params = settings
            data, perf = measure(
                [binary.resolve(), profile, hp, mode, "4", *map(str, params)]
            )
            header, *lines = data.decode().splitlines()
            require(header == control_header(series) and len(lines) == 2, key)
            for line in lines:
                print(series, line, sep=",", file=rows)
            writer.writerow(
                dict(zip(META[:4], (*key, 4)), **perf, sha256=sha256(data).hexdigest())
            )
            print(*key, perf["wall_s"], flush=True)


def check_supplemental(folder, results):
    cases = dict(diagnostics(results))
    confirmations = {}
    pairs = {key: [] for key in cases}
    h = COLUMNS["samples"].replace(",odyn,", ",variant,")
    for key, row in records(folder, "controls", ["series", *h.split(",")]):
        require(key in cases, key)
        del row["series"]
        pairs[key].append(row)
    seen = set()
    for key, cost in records(folder, "control-times", META):
        require(key in cases and key not in seen and cost["workers"] == "4", key)
        seen.add(key)
        series, profile, hp = key
        mode, seed, groups, warmup, cycles, bins = cases[key]
        a, b = pairs[key]
        header = control_header(series)
        raw = "\n".join([header, *(",".join(r.values()) for r in (a, b))]) + "\n"
        require(sha256(raw.encode()).hexdigest() == cost["sha256"], key)
        wall, user, system, rss = (float(cost[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in (wall, user, system, rss))
            and min(wall, user + system, rss) > 0,
            key,
        )
        if mode == "timing":
            ref = results["independent", profile, hp][1]
            require((a["variant"], b["variant"]) == ("immediate", "delayed"), key)
            # With exactly the same stream and grid, only the two Odyn
            # damage terms, pending ticks and estimates derived from them
            # can change. In particular cooldown, proc and rage stay fixed.
            for k, v in ref.items():
                if k not in ("odyn", "gain_pct", "gain_se_pp"):
                    require(a[k] == v, (key, k))
            for k, v in a.items():
                if k not in (
                    "variant",
                    "dps",
                    "odyn_direct",
                    "odyn_dot",
                    "odyn_ticks_per_s",
                    "odyn_carry_per_s",
                    "se",
                    "gain_pct",
                    "gain_se_pp",
                ):
                    require(b[k] == v, (key, k))
            for row in (a, b):
                close_ticks = float(row["odyn_ticks_per_s"]) + float(
                    row["odyn_carry_per_s"]
                )
                require(
                    isclose(close_ticks, 4 * float(row["odyn_per_s"]), abs_tol=1e-8),
                    key,
                )
            change = lambda k: float(b[k]) - float(a[k])
            require(
                isclose(
                    change("dps"),
                    change("odyn_direct") + change("odyn_dot"),
                    abs_tol=1e-8,
                ),
                key,
            )
            require(
                isclose(
                    float(b["gain_pct"]),
                    100 * change("dps") / float(a["dps"]),
                    abs_tol=1e-9,
                )
                and float(b["gain_se_pp"]) > 0,
                key,
            )
        else:
            rows = [
                {("odyn" if k == "variant" else k): v for k, v in r.items()}
                for r in (a, b)
            ]
            check_pair(key, {key: rows}, cases[key])
            if series == "confirm":
                confirmations[profile, hp] = rows
        print(*key, "gain / SE", b["gain_pct"], b["gain_se_pp"])
    require(seen == cases.keys(), "missing controls")
    return confirmations


def check(folder, supplement=None):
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
    if supplement:
        supplemental(supplement, folder, results)
    confirmations = check_supplemental(folder, results)
    # Replace the entire pair, including its baseline. Never mix a pilot
    # or a lower-budget estimate into the independent retry.
    for (series, profile, hp), pair in list(results.items()):
        if series == "adaptive":
            results["refined", profile, hp] = confirmations.get((profile, hp), pair)

    for series, reference in [
        ("coarse", "matrix"),
        ("control", "matrix"),
        ("fast", "independent"),
        ("adaptive", "independent"),
        ("refined", "independent"),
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
    for mode in ("adaptive", "refined"):
        ses = [
            float(r[1]["gain_se_pp"]) for (s, _, _), r in results.items() if s == mode
        ]
        print(
            mode,
            "gain SE pp max",
            max(ses),
            "met 0.08 pp",
            sum(se <= 0.08 for se in ses),
            "of",
            len(ses),
        )
    for mode in ("fast", "adaptive", "refined", "independent"):
        include = ("adaptive", "confirm") if mode == "refined" else (mode,)
        times = [
            row
            for name in ("measurements", "control-times")
            for (s, _, _), row in records(folder, name, META)
            if s in include
        ]
        print(
            mode,
            "wall s",
            sum(float(r["wall_s"]) for r in times),
            "cpu s",
            sum(float(r["user_s"]) + float(r["sys_s"]) for r in times),
            "peak MiB",
            max(float(r["max_rss_kib"]) for r in times) / 1024,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", nargs=2, type=Path, metavar=("BINARY", "FOLDER"))
    action.add_argument("--check", type=Path, metavar="FOLDER")
    action.add_argument(
        "--supplement", nargs=2, type=Path, metavar=("BINARY", "FOLDER")
    )
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    if args.check:
        check(args.check)
    else:
        binary, folder = args.run or args.supplement
        check(folder, binary)
