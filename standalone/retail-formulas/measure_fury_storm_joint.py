"""Reproduce the two restricted Storm controls or check saved CSVs offline.

--run NEW_DIRECTORY BINARY BEFORE_REUSE_BINARY launches only the two local
fury_storm_joint binaries. The unshared comparison uses commit 35949ecc.
"""

import argparse
import csv
from hashlib import sha256
from math import isclose, isfinite
from pathlib import Path
from statistics import mean

from measure_hybrid_scaling import measure

# workers, seed, batches, warmup, exact-rage weapon bins (zero = Five/1)
CONFIG = {
    "matrix": (1, 0, 0, 0, 0),
    "unshared": (4, 908173, 32, 4, 0),
    "serial": (1, 908173, 32, 4, 0),
    "paired": (4, 908173, 32, 4, 0),
    "long": (4, 908173, 128, 4, 0),
    "independent": (4, 730319, 128, 8, 0),
    **{f"exact{n}": (4, 730319, 128, 8, n) for n in (1, 4, 24)},
    "pilot": (4, 908173, 8, 4, 24),
    "fast": (4, 908173, 32, 4, 24),
    "exact48": (4, 128347, 512, 8, 48),
}
VARIANTS = ["base", "no_conductivity", "no_power"]
COMMON = "mode,health,variant,dps,gain_pct,lightning_dps,avatar_uptime,storm_per_s,power_per_s"
HEADERS = {
    "matrix": COMMON + ",states,links,residual",
    "samples": COMMON
    + ",se,gain_se_pp,unpaired_se_pp,steps,seed,batches,warmup,blocks",
    "limits": "mode,health,variant,error",
}


def cases():
    for series in CONFIG:
        for mode in ("compact", "extended"):
            if mode == "compact" and series in {"pilot", "fast", "exact48"}:
                continue
            for health in ("100", "15"):
                yield series, mode, health


def command(case, current, previous):
    series, mode, health = case
    exe = previous if series == "unshared" else current
    if series == "matrix":
        return [exe, mode, health, "matrix"]
    workers, seed, n, warmup, bins = CONFIG[series]
    args = [exe, mode, health, "sample", *map(str, (workers, seed, n, warmup, 64))]
    if bins:
        args.extend(["exact", str(bins)])
    return args


def table(case):
    if case[0] == "matrix":
        return "matrix" if case[1] == "compact" else "limits"
    return "samples"


def save(folder, execute):
    folder.mkdir()
    stats = []
    tables = {key: ["series," + header] for key, header in HEADERS.items()}
    for case in cases():
        series, mode, health = case
        data, timing = execute(case)
        key = table(case)
        header, *rows = data.decode().splitlines()
        if header != HEADERS[key]:
            raise ValueError(f"{case} unexpected result: {header}")
        tables[key].extend(series + "," + row for row in rows)
        stats.append(
            dict(
                series=series,
                mode=mode,
                health=health,
                workers=CONFIG[series][0],
                **timing,
                sha256=sha256(data).hexdigest(),
            )
        )
    for name, lines in tables.items():
        (folder / f"{name}.csv").write_text("\n".join(lines) + "\n")
    with (folder / "measurements.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, stats[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(stats)


def require(condition, case):
    if not condition:
        raise ValueError(f"invalid Storm control {case}")


def check(folder):
    grouped = {case: [] for case in cases()}
    for key, header in HEADERS.items():
        with (folder / f"{key}.csv").open() as f:
            reader = csv.DictReader(f)
            require(reader.fieldnames == ["series", *header.split(",")], key)
            for row in reader:
                case = row.pop("series"), row["mode"], row["health"]
                require(key == table(case), case)
                grouped[case].append(row)
    perf = {}
    with (folder / "measurements.csv").open() as f:
        for record in csv.DictReader(f):
            case = record["series"], record["mode"], record["health"]
            require(case not in perf, case)
            perf[case] = record
    require(perf.keys() == grouped.keys(), "measurements")
    for case, rows in grouped.items():
        series, mode, health = case
        key = table(case)
        raw = "\n".join([HEADERS[key], *(",".join(r.values()) for r in rows)]) + "\n"
        timing = perf[case]
        require(sha256(raw.encode()).hexdigest() == timing["sha256"], case)
        workers, seed, n, warmup, _ = CONFIG[series]
        require(int(timing["workers"]) == workers, case)
        for field in ("wall_s", "user_s", "sys_s", "max_rss_kib"):
            value = float(timing[field])
            require(
                isfinite(value) and (value >= 0 if field == "sys_s" else value > 0),
                case,
            )
        if key == "limits":
            require(
                len(rows) == 1
                and rows[0]["variant"] == "base"
                and rows[0]["error"] == "TooManyStates",
                case,
            )
            continue
        require([r["variant"] for r in rows] == VARIANTS, case)
        base = float(rows[0]["dps"])
        require(base > 0, case)
        if series == "serial":
            require(rows == grouped["paired", mode, health], case)
        for i, row in enumerate(rows):
            x = {k: float(v) for k, v in row.items() if k not in {"mode", "variant"}}
            require(all(map(isfinite, x.values())), case)
            require(
                0 < x["lightning_dps"] < x["dps"]
                and 0 < x["avatar_uptime"] < 1
                and x["storm_per_s"] > 0,
                case,
            )
            require((x["power_per_s"] == 0 if i == 2 else x["power_per_s"] > 0), case)
            require(
                isclose(100 * (x["dps"] / base - 1), x["gain_pct"], abs_tol=1e-10), case
            )
            if key == "matrix":
                require(
                    x["states"] > 0
                    and x["links"] >= x["states"]
                    and 0 <= x["residual"] < 1e-10,
                    case,
                )
                require(abs(x["avatar_uptime"] - 4 * x["storm_per_s"]) < 2e-6, case)
                continue
            require(
                (x["seed"], x["batches"], x["warmup"], x["blocks"])
                == (seed, n, warmup, 64),
                case,
            )
            require(
                x["steps"] > 0
                and x["se"] > 0
                and min(x["gain_se_pp"], x["unpaired_se_pp"]) >= 0,
                case,
            )
            if i == 1:
                require(
                    all(
                        row[k] == rows[0][k]
                        for k in (
                            "avatar_uptime",
                            "storm_per_s",
                            "power_per_s",
                            "steps",
                        )
                    ),
                    case,
                )
            if series == "unshared":
                paired = grouped["paired", mode, health][i]
                require(
                    all(
                        isclose(z, float(paired[k]), abs_tol=1e-10, rel_tol=1e-12)
                        for k, z in x.items()
                    ),
                    case,
                )
    return grouped, perf


def summary(folder):
    data, perf = check(folder)
    for mode, reference in (("compact", "matrix"), ("extended", "exact48")):
        print(mode, "reference", reference)
        for series in CONFIG:
            if (series, mode, "100") not in data:
                continue
            costs = [perf[series, mode, h] for h in ("100", "15")]
            wall = sum(float(r["wall_s"]) for r in costs)
            cpu = sum(float(r["user_s"]) + float(r["sys_s"]) for r in costs)
            rss = max(int(r["max_rss_kib"]) for r in costs)
            print(f"{series} wall={wall:.4f}s cpu={cpu:.4f}s rss={rss}KiB", end=" ")
            if series == "matrix" and mode == "extended":
                print("TooManyStates")
                continue

            def values(name):
                return data[name, mode, "100"] + data[name, mode, "15"]

            pairs = list(zip(values(series), values(reference)))
            dps = [abs(100 * (float(a["dps"]) / float(b["dps"]) - 1)) for a, b in pairs]
            gain = [
                abs(float(a["gain_pct"]) - float(b["gain_pct"]))
                for a, b in pairs
                if a["variant"] != "base"
            ]
            print(
                f"abs DPS mean/max={mean(dps):.4f}/{max(dps):.4f}% gain={mean(gain):.4f}/{max(gain):.4f}pp"
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check", type=Path)
    modes.add_argument(
        "--run", type=Path, nargs=3, metavar=("OUT", "BINARY", "BEFORE_REUSE")
    )
    args = p.parse_args()
    if args.run:
        out, current, previous = args.run
        save(out, lambda c: measure(command(c, current.resolve(), previous.resolve())))
    summary(args.check or args.run[0])
