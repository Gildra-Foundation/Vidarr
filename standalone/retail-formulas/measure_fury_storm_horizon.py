"""Cold paired measurements of fury_storm_horizon. --check only reads CSVs."""

import argparse
import csv
from hashlib import sha256
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import mean
from typing import NamedTuple

from measure_hybrid_scaling import PARAMS, measure

HEADER = (
    "pair,duration_us,bins,mode,seed,groups,limit,variant,entries,status,dps,se,"
    "gain_pct,gain_se_pp,lightning_dps,odyn_dps,wounds_dps,bloodbath_dot_dps,"
    "reck_seconds,reck_casts,execute_casts,rampage_casts,odyn_casts,"
    "final_interval_damage,decisions,work"
)
COLUMNS = HEADER.split(",")
META = ["series", "pair", "duration_us", "workers", *PARAMS, "sha256"]


class Case(NamedTuple):
    series: str
    pair: str
    seconds: int
    bins: int = 24
    mode: str = "sample"
    seed: int = 0
    groups: int = 0
    limit: int = 0
    workers: int = 4

    @property
    def key(self):
        return self.series, self.pair, self.seconds * 1_000_000

    def command(self, binary):
        _, pair, duration = self.key
        args = (self.limit,) if self.mode == "exact" else (self.seed, self.groups)
        return [
            binary,
            pair,
            *map(str, (duration, self.bins, self.workers, self.mode, *args)),
        ]


def cases():
    for pair in ("odyn", "massacre", "fresh"):
        yield Case("exact", pair, 6, mode="exact", limit=100_000)
        yield Case("short", pair, 6, seed=10901, groups=16384)
    yield Case("exact", "odyn", 120, mode="exact", limit=100_000)
    for pair in ("odyn", "massacre"):
        for seconds in ((120, 30, 300) if pair == "odyn" else (120,)):
            yield Case("fast", pair, seconds, seed=555001, groups=512)
            yield Case("medium", pair, seconds, seed=666013, groups=4096)
            yield Case("independent", pair, seconds, bins=48, seed=777017, groups=16384)
        yield Case("phases", pair, 120, bins=48, mode="phases", seed=444019, groups=128)
    yield Case("serial", "odyn", 120, seed=555001, groups=512, workers=1)
    yield Case("same_seed", "odyn", 120, seed=777017, groups=16384)


def require(condition, detail):
    if not condition:
        raise ValueError(f"invalid horizon measurement {detail}")


def run(binary, folder):
    binary = binary.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "measurements.csv").open("x", newline="") as out, (
        folder / "predictions.csv"
    ).open("x") as predictions:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(META)
        print("series," + HEADER, file=predictions)
        for c in cases():
            data, perf = measure(c.command(binary))
            header, *lines = data.decode().splitlines()
            require(header == HEADER and len(lines) == 2, c)
            for line in lines:
                print(c.series, line, sep=",", file=predictions)
            writer.writerow(
                [
                    *c.key,
                    c.workers,
                    *(perf[k] for k in PARAMS),
                    sha256(data).hexdigest(),
                ]
            )
            out.flush()
            predictions.flush()
            print(*c.key, perf["wall_s"], perf["max_rss_kib"], flush=True)


def read(path, fields):
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames == fields, path)
        rows = list(reader)
    require(all(None not in r and None not in r.values() for r in rows), path)
    return rows


def check_pair(c, pair):
    resolved = all(row["status"] == "ok" for row in pair)
    for i, row in enumerate(pair):
        label = (*c.key, i)
        expected = (
            c.series,
            c.pair,
            c.key[2],
            c.bins,
            c.mode,
            c.seed,
            c.groups,
            c.limit,
            i,
            69 + i,
        )
        require(tuple(row.values())[:10] == tuple(map(str, expected)), label)
        if row["status"] != "ok":
            require(c.mode == "exact" and row["status"] == "TooManyStates", label)
            require(not any(row[k] for k in COLUMNS[10:]), label)
            print(*label, row["status"])
            continue
        empty = set()
        if not resolved:
            empty.update(("gain_pct", "gain_se_pp"))
        if c.mode == "phases":
            empty.update(("decisions", "final_interval_damage"))
            if i:
                empty.add("gain_se_pp")
        require({k for k, v in row.items() if not v} == empty, label)
        x = {k: float(row[k]) for k in COLUMNS[10:] if k not in empty}
        for k, v in x.items():
            require(isfinite(v) and (v >= 0 or k == "gain_pct"), (label, k))
        work = int(row["work"])
        dps = x["dps"]
        require(work > 0 and dps > 0, label)
        if resolved:
            gain = 100 * (dps / float(pair[0]["dps"]) - 1)
            require(isclose(gain, x["gain_pct"], abs_tol=1e-8), label)
            if not i or c.mode == "exact":
                require(x["gain_se_pp"] == 0, label)
        tol = 1e-8
        require(sum(x[k] for k in COLUMNS[14:18]) <= dps * (1 + tol), label)
        casts = x["odyn_casts"]
        require(casts <= ceil(c.seconds / 45) + tol, label)
        require((casts > 0) == (x["odyn_dps"] > 0), label)
        if c.pair == "odyn" and i == 0:
            require(casts == 0, label)
        require(x["execute_casts"] > 0 or x["wounds_dps"] == 0, label)
        reck, active = x["reck_casts"], x["reck_seconds"]
        require(0 < active <= min(c.seconds, 18 * reck) + tol, label)
        if c.mode == "phases":
            require(isclose(active, 18 * reck, abs_tol=tol), label)
            require(work >= 2 * c.groups * (8 + 64), label)
            continue
        # First use at zero, no overlap. Only the last use can be clipped.
        require(
            reck >= 1 - tol
            and active + tol >= max(min(c.seconds, 18), 18 * (reck - 1)),
            label,
        )
        require(x["final_interval_damage"] <= dps * c.seconds * (1 + tol), label)
        require(
            x["decisions"] + tol
            >= max(1, x["execute_casts"] + x["rampage_casts"] + casts),
            label,
        )
        if c.mode == "exact":
            require(x["se"] == 0 and work <= c.limit, label)
        else:
            require(isclose(x["decisions"] * c.groups, work, abs_tol=tol), label)


def summarize(results, costs):
    for series in dict.fromkeys(key[0] for key in results):
        subset = [v for k, v in costs.items() if k[0] == series]
        print(
            series,
            len(subset),
            "processes, wall s",
            sum(t[0] for t in subset),
            "cpu s",
            sum(t[1] + t[2] for t in subset),
            "peak MiB",
            max(t[3] for t in subset) / 1024,
        )
        if series in ("exact", "independent", "serial"):
            continue
        reference = "exact" if series == "short" else "independent"
        dps, gains = [], []
        for (s, pair, duration), rows in results.items():
            if s != series:
                continue
            ref = results[reference, pair, duration]
            for a, b in zip(rows, ref, strict=True):
                if b["status"] == "ok":
                    dps.append(abs(100 * (float(a["dps"]) / float(b["dps"]) - 1)))
            if ref[1]["gain_pct"]:
                gains.append(
                    abs(float(rows[1]["gain_pct"]) - float(ref[1]["gain_pct"]))
                )
        for metric, values in [("DPS %", dps), ("gain pp", gains)]:
            if values:
                print(
                    series,
                    "vs",
                    reference,
                    len(values),
                    metric,
                    "mean/max",
                    mean(values),
                    max(values),
                )


def check(folder):
    schedule = list(cases())
    costs, results, full = {}, {}, {}
    predictions = read(folder / "predictions.csv", ["series", *COLUMNS])
    times = read(folder / "measurements.csv", META)
    require(
        len(predictions) == 2 * len(schedule) and len(times) == len(schedule),
        "coverage",
    )
    for j, (c, timing) in enumerate(zip(schedule, times, strict=True)):
        require(
            c.key not in costs
            and tuple(timing.values())[:4] == tuple(map(str, (*c.key, c.workers))),
            c.key,
        )
        costs[c.key] = perf = tuple(float(timing[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in perf)
            and min(perf[0], perf[1] + perf[2], perf[3]) > 0,
            c.key,
        )
        pair = predictions[2 * j : 2 * j + 2]
        text = (
            "\n".join([HEADER, *(",".join(row[k] for k in COLUMNS) for row in pair)])
            + "\n"
        )
        require(sha256(text.encode()).hexdigest() == timing["sha256"], c.key)
        check_pair(c, pair)
        results[c.key] = pair
        # The same full build must be independent of its paired baseline.
        # Only the gain and its uncertainty depend on that baseline.
        key = c.seconds, c.bins, c.mode, c.seed, c.groups, c.limit
        values = tuple(
            pair[1][k] for k in COLUMNS[9:] if k not in ("gain_pct", "gain_se_pp")
        )
        require(full.setdefault(key, values) == values, ("full profile", c.key))
    for (s, pair, duration), rows in results.items():
        if s == "serial":
            parallel = results["fast", pair, duration]
            require(
                all(
                    list(a.values())[1:] == list(b.values())[1:]
                    for a, b in zip(rows, parallel, strict=True)
                ),
                ("worker count", pair, duration),
            )
    print(len(results), "processes verified")
    summarize(results, costs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", nargs=2, type=Path, metavar=("BINARY", "NEW_FOLDER"))
    action.add_argument("--check", type=Path, metavar="FOLDER")
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.run[1] if args.run else args.check)
