"""Retrospective checks of the series 25 rage grids and synchronized swing bins.

Only reads saved inputs. No simulator, Rust executable or external lookups.
The M70 columns 'dps' and 'error_pct' refer to the original forecasts only.
Every new difference below uses 'simc_dps' and a fresh matched baseline.
"""

import argparse
import csv
from hashlib import sha256
from math import fsum
from pathlib import Path
from statistics import mean

import check_fury_blood_pairs as paired
from check_fury_blood_uncertainty import interval
import check_rotation_report as report
from check_rotation_report import number, require
import measure_fury_blood as study
import verify_fury_blood as blood
from verify_fury_rotation import CASES

ORIGINAL = (5, 1)
GRIDS = ((5, 2), (2, 2), (2, 3))
WORST = (15, "high", "slayer", 1, 1)


def files(grid):
    step, bins = grid
    if grid == ORIGINAL:
        return blood.FORECAST
    return {h: f"blood-{step}-{bins}-{h}.csv" for h in blood.PHASES}


def measurements(folder, grids, optional=False):
    path = folder / "measurements.csv"
    expected = {f for grid in grids for f in files(grid).values()}
    require(
        {p.name for p in folder.glob("*.csv") if p != path} == expected,
        "unexpected grid files",
    )
    if optional and not path.exists():
        return {}
    values = {}
    for r in report.rows(
        path.read_bytes(), path.name, {"file", "seconds", "max_rss_kib", "sha256"}
    ):
        name = r["file"]
        require(name in expected and name not in values, "duplicate or unknown process")
        seconds = number(r["seconds"], name)
        rss = int(r["max_rss_kib"])
        require(seconds > 0 and rss > 0, "invalid time or peak RSS")
        require(
            sha256((folder / name).read_bytes()).hexdigest() == r["sha256"],
            "forecast digest",
        )
        values[name] = seconds, rss
    require(values.keys() == expected, "missing process")
    return {
        grid: (
            fsum(values[name][0] for name in files(grid).values()),
            max(values[name][1] for name in files(grid).values()),
        )
        for grid in grids
    }


def row_key(h, r):
    flags = tuple(r[k] for k in blood.FLAGS)
    require(flags in {("0", "0"), ("0", "1"), ("1", "0"), ("1", "1")}, "invalid flags")
    pair = r["profile"], r["branch"]
    require(pair in CASES, "unexpected pair")
    return (h, *pair, *map(int, flags))


def forecast(path, h, grid):
    step, bins = grid
    execute = h == 15
    parts = set(report.COMPONENTS)
    if execute:
        parts.add("execute")
    schema = report.schema(False, True, parts) | set(blood.FLAGS)
    if bins != 1:
        schema.add("weapon_bins")
    found = {}
    blocks = {flags: {} for flags in blood.TALENTS}
    for r in report.rows(path.read_bytes(), path.name, schema):
        key = row_key(h, r)
        require(key not in found, "duplicate forecast")
        require(
            r["grid"] == {5: "Five", 2: "Two"}[step]
            and r.get("weapon_bins", "1") == str(bins),
            "grid or weapon bins",
        )
        require(
            r["heroes"] == "1" and (not execute or r["execute_phase"] == "1"),
            "hero or phase",
        )
        states, links = int(r["states"]), int(r["links"])
        require(
            0 < states <= min(2**20, links) and links <= 2**24, "state or link bound"
        )
        row = {
            k: number(v, k)
            for k, v in r.items()
            if k not in {"profile", "branch", "grid", *blood.FLAGS}
        }
        require(
            min(row.values()) >= 0 and row["residual"] <= 1e-10, "metric or residual"
        )
        require(row["idle"] <= 1 and row["enrage"] <= 1, "uptime")
        slayer = key[2] == "slayer"
        if execute:
            report.executioner(row, str(key), False, slayer)
        report.check_rage(row, str(key))
        inactive = {"tc", "lightning"} if slayer else {"ww", "slayer"}
        for k in parts:
            require((row[f"{k}_dps"] > 0) == (k not in inactive), f"{key} {k} damage")
            if k != "auto":
                require(
                    (row[f"{k}_per_s"] > 0) == (k not in inactive), f"{key} {k} rate"
                )
        total = fsum(row[f"{k}_dps"] for k in parts)
        require(
            abs(total - row["dps"]) <= (len(parts) + 1) * 5e-7 + 1e-8, "DPS accounting"
        )
        found[key] = row
        blocks[key[-2:]][key[1:3]] = row
    require(all(b.keys() == set(CASES) for b in blocks.values()), "missing forecast")
    blood.check_changes(blocks)
    return found


def references():
    # Verify both original manifests, actor hashes, seed, duration,
    # reference damage and original forecast identities before joining.
    study.audit(paired.FOLDER)
    paired.frozen(paired.FOLDER)
    refs = {}
    for h, name in blood.REFERENCE.items():
        with (paired.FOLDER / name).open() as stream:
            for row in csv.DictReader(stream):
                key = row_key(h, row)
                refs[key] = row
    blocks = paired.audit(paired.FOLDER / "paired/sample.csv")
    return refs, {s: paired.summary(block) for s, block in blocks.items()}


def compare(forecasts, refs):
    require(forecasts.keys() == refs.keys(), "unmatched cases")
    result = {}
    for key, r in forecasts.items():
        before = (*key[:3], 0, 0)
        mean_dps = float(refs[key]["simc_dps"])
        lo, hi = interval(refs[key])
        gain = 100 * (r["dps"] / forecasts[before]["dps"] - 1)
        external = 100 * (mean_dps / float(refs[before]["simc_dps"]) - 1)
        result[key] = dict(
            dps_pct=100 * (r["dps"] / mean_dps - 1),
            inside=lo <= r["dps"] <= hi,
            gain_pp=gain - external,
            both=r["dps"],
            gain=gain,
            bt=100
            * (r["bt_dps"] - forecasts[before]["bt_dps"])
            / forecasts[before]["dps"],
            rb=100
            * (r["rb_dps"] - forecasts[before]["rb_dps"])
            / forecasts[before]["dps"],
            rampage_per_1000=1000 * r["rampage_per_s"],
            execute_per_1000=1000 * r.get("execute_per_s", 0),
        )
    return result


def summarize(results, branch):
    block = {k: r for k, r in results.items() if branch is None or k[2] == branch}
    dps = [abs(r["dps_pct"]) for r in block.values()]
    gains = [abs(r["gain_pp"]) for key, r in block.items() if any(key[-2:])]
    return (
        len(dps),
        mean(dps),
        max(dps),
        sum(r["inside"] for r in block.values()),
        len(gains),
        mean(gains),
        max(gains),
    )


def audit(folder):
    refs, independent = references()
    original = paired.FOLDER / "renewal"
    processes = measurements(original, [ORIGINAL])
    processes.update(measurements(folder, GRIDS, optional=True))
    results = {}
    for grid in (ORIGINAL, *GRIDS):
        where = original if grid == ORIGINAL else folder
        forecasts = {}
        for h, name in files(grid).items():
            forecasts.update(forecast(where / name, h, grid))
        if grid == ORIGINAL:
            require(
                all(r["dps"] == float(refs[k]["dps"]) for k, r in forecasts.items()),
                "changed renewal baseline",
            )
        results[grid] = compare(forecasts, refs)
    return processes, results, independent


def show(processes, results, independent):
    print(
        "grid branch n_DPS mean_abs_pct max_abs_pct inside95 n_gains mean_abs_pp max_abs_pp"
    )
    for grid, block in results.items():
        name = "%d-%d" % grid
        for branch in [None, "slayer", "thane"]:
            print(
                name,
                branch or "all",
                *(
                    f"{v:.7f}" if isinstance(v, float) else v
                    for v in summarize(block, branch)
                ),
            )
        if grid in processes:
            print(name, "seconds RSS_KiB", *processes[grid])
        else:
            print(name, "no measurements.csv")
        focus = block[WORST]
        print(
            name,
            "15 high slayer both",
            *(f"{k}={v:.7f}" for k, v in focus.items() if k != "inside"),
        )
        for seconds, stats in independent.items():
            for k, metric in [
                ("gain", "gain_pp"),
                ("bt", "bt_pp"),
                ("rb", "rb_pp"),
                ("both", "both"),
                ("rampage_per_1000", "rampage_per_1000"),
                ("execute_per_1000", "execute_per_1000"),
            ]:
                m, se = stats[metric]
                half = 2.13145 * se
                diff = focus[k] - m
                print(
                    name,
                    seconds,
                    metric,
                    "M70 [lo hi] gap inside",
                    *(f"{v:.7f}" for v in (m, m - half, m + half, diff)),
                    abs(diff) <= half,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=paired.FOLDER / "resolution")
    show(*audit(parser.parse_args().folder))
