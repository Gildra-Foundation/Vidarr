"""Cold Slayer measurements on the local Rust example. --check reads files only."""

import argparse
import csv
import os
from hashlib import sha256
from math import hypot, isclose, isfinite
from pathlib import Path
from statistics import mean, median
from typing import NamedTuple

from measure_fury_storm_horizon import read, require
from measure_fury_storm_wounds import following_seed
from measure_hybrid_scaling import PARAMS, measure

PROFILES = ("MID1", "MID2")
OMIT = (0, 117385, 134032, 136735, 112271, 137472)
SHORT_US, LONG_US = 6_000_000, 120_000_000
CAP, SHORT, FAST, REFERENCE = 150_000, 32_768, 4096, 32_768
SEED, REPEATS, WORKERS = 1, 3, 4
FIELDS = (
    "profile mode duration_us budget seed off_hand_us omit entries included omitted "
    "omnium status dps se gain_pct gain_se_pp slayer_dps executioner_bonus_dps "
    "slayer_hits demise_grants odyn_dps wounds_dps bloodbath_dot_dps reck_seconds "
    "reck_casts execute_casts rampage_casts odyn_casts final_interval_damage decisions "
    "gushing_dps rend_dps gushing_applications rend_applications work"
).split()
META = ["file", "repeat", "workers", *PARAMS, "sha256"]


class Case(NamedTuple):
    profile: str
    series: str
    mode: str
    duration_us: int
    budget: int
    seed: int
    workers: int = WORKERS
    repeat: int = 1

    @property
    def file(self):
        return f"{self.profile}-{self.series}.tsv"

    @property
    def args(self):
        return self.profile, self.mode, self.duration_us, self.budget, self.seed


def cases():
    # Reserve distinct blocks of the Rust stream for each sampled series.
    require(SHORT + FAST + REFERENCE <= 1 << 32 and REFERENCE > FAST, "budgets")
    fast = following_seed(SEED, SHORT)
    reference = following_seed(fast, FAST)
    for p in PROFILES:
        yield Case(p, "exact", "exact", SHORT_US, CAP, 0)
        yield Case(p, "short", "fixed", SHORT_US, SHORT, SEED)
        yield Case(p, "cap", "exact", LONG_US, CAP, 0)
        for i in range(REPEATS):
            for workers in ((WORKERS, 1) if i % 2 else (1, WORKERS)):
                yield Case(p, "fast", "charge", LONG_US, FAST, fast, workers, i + 1)
        yield Case(p, "reference", "charge", LONG_US, REFERENCE, reference)


def archive(data):
    # Quote a final empty TSV field so whitespace trimming in editors
    # cannot remove the delimiters for unavailable metrics at the cap.
    return data.replace(b"\t\n", b'\t""\n')


def run(binary, folder):
    binary = binary.resolve(strict=True)
    folder.mkdir(parents=True, exist_ok=False)
    frozen = {}
    with (folder / "measurements.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(META)
        for c in cases():
            data, perf = measure([binary, *map(str, (*c.args, c.workers))])
            data = archive(data)
            if c.file in frozen:
                require(frozen[c.file] == data, ("worker or repeat disagreement", c))
            else:
                frozen[c.file] = data
                (folder / c.file).write_bytes(data)
            writer.writerow(
                [
                    c.file,
                    c.repeat,
                    c.workers,
                    *(perf[k] for k in PARAMS),
                    sha256(data).hexdigest(),
                ]
            )
            stream.flush()
            print(c.file, c.repeat, c.workers, perf["wall_s"], flush=True)


def ids(text):
    values = list(map(int, text.split(","))) if text else []
    require(values == sorted(set(values)) and all(i > 0 for i in values), text)
    return set(values)


def metrics(c, row, omit, base):
    label = c.file, omit
    x = {k: float(row[k]) for k in FIELDS[12:]}
    for k, v in x.items():
        require(isfinite(v) and (v >= 0 or k == "gain_pct"), (label, k))
    seconds = c.duration_us / 1e6
    dps, work, tol = x["dps"], int(row["work"]), 1e-8
    require(dps > 0 and work > 0, label)
    parts = (
        "slayer_dps",
        "executioner_bonus_dps",
        "odyn_dps",
        "wounds_dps",
        "bloodbath_dot_dps",
        "gushing_dps",
        "rend_dps",
    )
    require(sum(x[k] for k in parts) <= dps * (1 + tol), label)
    require(x["final_interval_damage"] <= seconds * dps * (1 + tol), label)
    require(
        0 < x["reck_seconds"] <= seconds + tol and x["reck_casts"] >= 1 - tol, label
    )
    casts = x["execute_casts"] + x["rampage_casts"] + x["odyn_casts"]
    # Each Gushing Wound comes from Bloodthirst/Bloodbath and each Rend
    # from Whirlwind. Neither overlaps the three casts above on this list.
    applications = x["gushing_applications"] + x["rend_applications"]
    require(
        x["decisions"] + tol >= max(1, casts + applications, x["slayer_hits"]), label
    )
    require(x["demise_grants"] <= x["slayer_hits"] + tol, label)
    if omit == 117385:
        require(x["demise_grants"] == 0, label)
    elif c.mode == "exact":
        # Only the full law averages the same stack history as the grants.
        # Conditional means on sampled paths need not leave 0..2 stacks.
        require(-tol <= x["slayer_hits"] - 3 * x["demise_grants"] <= 2 + tol, label)
    if omit == 136735:
        require(x["odyn_casts"] == x["odyn_dps"] == 0, label)
    if omit == 112271:
        require(x["gushing_applications"] == x["gushing_dps"] == 0, label)
    if omit == 137472:
        require(x["rend_applications"] == x["rend_dps"] == 0, label)
    if c.mode == "exact":
        require(x["se"] == 0 and work <= c.budget, label)
    else:
        require(isclose(x["decisions"] * c.budget, work), label)
    if not omit:
        require(x["gain_pct"] == x["gain_se_pp"] == 0, label)
    else:
        ratio = dps / base["dps"]
        require(isclose(x["gain_pct"], 100 * (ratio - 1), abs_tol=tol), label)
        # A paired delta-method SE must respect the two marginal SEs
        # even though their covariance is not included in the TSV.
        a = 100 * x["se"] / base["dps"]
        b = 100 * ratio * base["se"] / base["dps"]
        require(abs(a - b) - tol <= x["gain_se_pp"] <= a + b + tol, label)
    return x


def validate(c, data, builds):
    reader = csv.DictReader(data.decode().splitlines(), delimiter="\t")
    require(reader.fieldnames == FIELDS, c.file)
    rows = {}
    delay = "" if c.mode == "charge" else 50_000
    for row, omit in zip(reader, OMIT if c.mode == "charge" else (0,), strict=True):
        label = c.file, omit
        require(None not in row and None not in row.values(), label)
        expected = (*c.args, delay, omit, 63 - bool(omit))
        require(tuple(row.values())[:8] == tuple(map(str, expected)), label)
        active, excluded, runes = (ids(row[k]) for k in FIELDS[8:11])
        require(
            len(active) == int(row["entries"]) and len(active | excluded) == 75, label
        )
        require(not (active & excluded or (active | excluded) & runes), label)
        require(len(runes) == (5 if c.profile == "MID2" else 0), label)
        if omit:
            require(omit in excluded, label)
            active.add(omit)
            excluded.remove(omit)
        build = active, excluded, runes
        require(builds.setdefault(c.profile, build) == build, label)
        if c.series == "cap":
            require(
                row["status"] == "TooManyStates"
                and not any(row[k] for k in FIELDS[12:]),
                label,
            )
        else:
            require(row["status"] == "ok", label)
            rows[omit] = metrics(c, row, omit, rows.get(0))
    return rows


def summarize(results, costs):
    walls = {}
    for key, times in costs.items():
        wall, cpu, rss = zip(*times)
        walls[key] = median(wall)
        print(
            *key,
            "runs",
            len(times),
            "median wall s",
            median(wall),
            "median cpu s",
            median(cpu),
            "peak MiB",
            max(rss) / 1024,
        )
    short_errors = []
    for p in PROFILES:
        exact, short = (results[p, s][0] for s in ("exact", "short"))
        difference = abs(short["dps"] - exact["dps"])
        if short["se"]:
            z = difference / short["se"]
        else:
            z = 0.0 if difference == 0 else float("inf")
        short_errors.append(z)
        print(
            p,
            "short exact/sample DPS",
            exact["dps"],
            short["dps"],
            "SE units",
            z,
            "long exact TooManyStates",
            CAP,
        )
        fast, ref = (results[p, s] for s in ("fast", "reference"))
        print(
            p,
            "fast speedup",
            walls[p, "fast", 1] / walls[p, "fast", WORKERS],
            "base fast/reference DPS",
            fast[0]["dps"],
            ref[0]["dps"],
        )
        fast_order = sorted(fast, key=lambda i: -fast[i]["gain_pct"])
        ref_order = sorted(ref, key=lambda i: -ref[i]["gain_pct"])
        print(p, "fast/reference order by omitted entry", fast_order, ref_order)
        errors = []
        for omit in OMIT[1:]:
            a, b = fast[omit], ref[omit]
            errors.append(abs(a["gain_pct"] - b["gain_pct"]))
            print(
                p,
                omit,
                "fast/reference gain %",
                a["gain_pct"],
                b["gain_pct"],
                "difference SE pp",
                hypot(a["gain_se_pp"], b["gain_se_pp"]),
            )
        print(p, "mean/max absolute gain difference pp", mean(errors), max(errors))
    print("Maximum short disagreement in SE units", max(short_errors))


def check(folder):
    schedule = list(cases())
    require(
        {p.name for p in folder.glob("*.tsv")} == {c.file for c in schedule}, "coverage"
    )
    builds, results, costs = {}, {}, {}
    records = read(folder / "measurements.csv", META)
    for c, timing in zip(schedule, records, strict=True):
        require(
            tuple(timing.values())[:3] == (c.file, str(c.repeat), str(c.workers)), c
        )
        wall, user, system, rss = (float(timing[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in (wall, user, system, rss))
            and min(wall, user + system, rss) > 0,
            c,
        )
        costs.setdefault((c.profile, c.series, c.workers), []).append(
            (wall, user + system, rss)
        )
        data = (folder / c.file).read_bytes()
        require(sha256(data).hexdigest() == timing["sha256"], c)
        key = c.profile, c.series
        if key not in results:
            results[key] = validate(c, data, builds)
    print(len(records), "processes verified")
    summarize(results, costs)
    return results, costs


def compare(separate, shared):
    a, prior = check(separate)
    b, current = check(shared)
    count = 0
    for key, rows in a.items():
        for omit, row in rows.items():
            for field, value in row.items():
                other = b[key][omit][field]
                require(
                    isclose(value, other, rel_tol=1e-10, abs_tol=1e-10),
                    (key, omit, field, value, other),
                )
            count += 1
    print(count, "paired forecasts verified")
    for profile in PROFILES:
        for workers in (1, WORKERS):
            key = profile, "fast", workers
            for j, label in enumerate(("wall", "CPU")):
                before = median(x[j] for x in prior[key])
                after = median(x[j] for x in current[key])
                print(
                    profile,
                    workers,
                    label,
                    "separate/shared",
                    before,
                    after,
                    "ratio",
                    before / after,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", type=Path, metavar="NEW_DIR")
    action.add_argument("--check", type=Path, metavar="DIR")
    action.add_argument("--compare", nargs=2, type=Path, metavar=("SEPARATE", "SHARED"))
    target = Path(
        os.environ.get("CARGO_TARGET_DIR", Path(__file__).with_name("target"))
    )
    parser.add_argument(
        "--binary", type=Path, default=target / "release/examples/fury_slayer_horizon"
    )
    args = parser.parse_args()
    if args.run:
        run(args.binary, args.run)
    if args.compare:
        compare(*args.compare)
    else:
        check(args.run or args.check)
