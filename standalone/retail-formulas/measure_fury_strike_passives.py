"""Freeze 32 single-target forecasts, then run their independent M70 controls."""

import argparse
import csv
from pathlib import Path
from statistics import mean
import sys

from check_rotation_report import require
from measure_fury_rotation import measure
from measure_fury_sudden import manifest
import verify_fury_rotation as base
import verify_fury_strike_passives as study

FORECAST = {h: f"strikes-{h}.csv" for h in study.PHASES}
REFERENCE = {h: f"reference-{h}.csv" for h in study.PHASES}


def run(binary, folder, simc):
    require(sys.platform.startswith("linux"), "Linux RSS required")
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for h, file in FORECAST.items():
        cmd = [binary, "5", "--heroes", "--strike-passives"]
        if h == 15:
            cmd.append("--execute")
        records.append(measure(cmd, folder / file))
        study.groups(folder / file, h)
    for h, file in REFERENCE.items():
        cmd = [
            sys.executable,
            "-B",
            Path(study.__file__).resolve(),
            folder / FORECAST[h],
            str(h),
            "--simc",
            simc,
        ]
        records.append(measure(cmd, folder / file))
        study.groups(folder / file, h, True)
    with (folder / "measurements.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def validate_effects(block, key, flags, original, current):
    trained, force = flags
    for name, value in current["parts"].items():
        source = (
            (0, force)
            if name == "bt"
            else ((trained, 0) if name in {"ww", "tc", "rb"} else (0, 0))
        )
        start = original["parts"][name]
        require(
            abs(value - block[source][key]["parts"][name]) < 1e-8,
            "passive cross-effect",
        )
        if start > 0 and any(source):
            require(value > start, "missing modifier")
            if name == "bt":
                # M70 applies 5% direct damage, without a second crit bonus.
                # Independent six-decimal rounding in each Rust CSV column.
                require(
                    abs(value - 1.05 * start) < 1.1e-6, "unexpected Bloodthirst scale"
                )
        else:
            require(abs(value - start) < 1e-8, "unexpected modifier")


def audit(folder):
    files = [*FORECAST.values(), *REFERENCE.values()]
    records = manifest(folder, [folder / f for f in files[:-1]], files[-1])
    totals = []
    for h, file in FORECAST.items():
        pred = study.groups(folder / file, h)
        obs = study.groups(folder / REFERENCE[h], h, True)
        for key in base.CASES:
            a, b = pred[0, 0][key], obs[0, 0][key]
            for flags in study.TALENTS:
                x, y = pred[flags][key], obs[flags][key]
                require(x["dps"] == y["dps"], "reference forecast changed")
                for block, original_case, current in ((pred, a, x), (obs, b, y)):
                    validate_effects(block, key, flags, original_case, current)
                dps_error = 100 * (x["dps"] / y["total"] - 1)
                gain = 100 * (x["dps"] / a["dps"] - 1)
                ref_gain = 100 * (y["total"] / b["total"] - 1)
                totals.append(
                    dict(
                        health=h,
                        pair=key,
                        flags=flags,
                        error_pct=dps_error,
                        gain_pct=gain,
                        simc_gain_pct=ref_gain,
                        gain_error_pp=gain - ref_gain,
                    )
                )
    return records, totals


def show(records, totals):
    for record in records:
        print(record["file"], record["seconds"], "с, RSS", record["max_rss_kib"], "КиБ")
    for row in totals:
        print(
            row["health"],
            *row["pair"],
            *row["flags"],
            *(
                f"{row[k]:+.6f}"
                for k in ("error_pct", "gain_pct", "simc_gain_pct", "gain_error_pp")
            ),
        )
    for mode in (None, *study.TALENTS):
        group = [r for r in totals if mode is None or r["flags"] == mode]
        for field in ("error_pct", "gain_error_pp"):
            values = [
                abs(r[field]) for r in group if field == "error_pct" or any(r["flags"])
            ]
            if values:
                print(
                    mode,
                    field,
                    len(values),
                    f"{mean(values):.7f}",
                    f"{max(values):.7f}",
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--simc", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.check:
        if args.binary or args.folder or args.simc:
            parser.error("--check cannot run executables")
        folder = args.check
    else:
        if not (args.binary and args.folder):
            parser.error("provide BINARY NEW_FOLDER or --check FOLDER")
        folder = args.folder.resolve()
        run(args.binary.resolve(), folder, (args.simc or base.SIMC).resolve())
    show(*audit(folder))
