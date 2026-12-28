"""Measure both single-target Fury blood talent phases before starting M70."""

import argparse
import csv
from pathlib import Path
from statistics import mean
import sys

from check_rotation_report import require
from measure_fury_rotation import measure
from measure_fury_sudden import manifest
import verify_fury_blood as study
import verify_fury_rotation as base


def run(binary, folder, simc):
    require(sys.platform.startswith("linux"), "Linux RSS required")
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for h, file in study.FORECAST.items():
        cmd = [binary, "5", "--heroes", "--blood"]
        if h == 15:
            cmd.append("--execute")
        records.append(measure(cmd, folder / file))
        study.groups(folder / file, h)
    for h, file in study.REFERENCE.items():
        cmd = [
            sys.executable,
            "-B",
            Path(study.__file__).resolve(),
            folder,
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


def change(x, a):
    """Normalize each source change to total DPS with both talents disabled."""
    effects = {
        k: 100 * (x["parts"][k] - a["parts"][k]) / a["total"] for k in ("bt", "rb")
    }
    gain = 100 * (x["total"] / a["total"] - 1)
    return dict(gain=gain, **effects, other=gain - sum(effects.values()))


def audit(folder):
    files = [*study.FORECAST.values(), *study.REFERENCE.values()]
    records = manifest(folder, [folder / f for f in files[:-1]], files[-1])
    totals = []
    for h, file in study.FORECAST.items():
        predicted = study.groups(folder / file, h)
        observed = study.groups(folder / study.REFERENCE[h], h, True)
        for key in base.CASES:
            for flags in study.TALENTS:
                x, y = predicted[flags][key], observed[flags][key]
                require(x["dps"] == y["dps"], "reference forecast changed")
                expected = change(x, predicted[0, 0][key])
                control = change(y, observed[0, 0][key])
                totals.append(
                    dict(
                        health=h,
                        pair=key,
                        flags=flags,
                        error_pct=100 * (x["total"] / y["total"] - 1),
                        gain_pct=expected["gain"],
                        simc_gain_pct=control["gain"],
                        **{
                            f"{k}_error_pp": v - control[k] for k, v in expected.items()
                        },
                    )
                )
    return records, totals


def show(records, totals):
    for record in records:
        print(record["file"], record["seconds"], "с, RSS", record["max_rss_kib"], "КиБ")
    fields = (
        "error_pct",
        "gain_pct",
        "simc_gain_pct",
        "gain_error_pp",
        "bt_error_pp",
        "rb_error_pp",
        "other_error_pp",
    )
    print("health profile branch", *study.FLAGS, *fields)
    for row in totals:
        print(
            row["health"],
            *row["pair"],
            *row["flags"],
            *(f"{row[k]:+.7f}" for k in fields),
        )
    print("flags metric count mean_absolute max_absolute")
    for mode in (None, *study.TALENTS):
        group = [r for r in totals if mode is None or r["flags"] == mode]
        for field in ("error_pct", *fields[3:]):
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
