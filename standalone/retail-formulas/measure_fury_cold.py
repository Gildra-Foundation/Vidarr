"""Measure both Cold Steel forecasts, then run the independent M70 controls.

Use BINARY NEW_FOLDER [--simc PATH] to collect or --check FOLDER to
verify a saved comparison including uncertainty of sampled SimC means.
With --refined, --resolution DIR stores or checks a separate 2/2 forecast
against the same original controls without replacing the first forecast.
"""

import argparse
import csv
from pathlib import Path
from statistics import mean
import sys

from check_fury_blood_uncertainty import gain_interval, interval
from check_rotation_report import require
from measure_fury_rotation import measure
from measure_fury_sudden import manifest
import verify_fury_cold as study
import verify_fury_rotation as base


def run(binary, folder, simc):
    require(sys.platform.startswith("linux"), "Linux RSS required")
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for h, file in study.FORECAST.items():
        cmd = [binary, "5", "--heroes", "--cold"]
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
    """Split the talent gain into Gushing Wound and all rotation changes."""
    bleed = 100 * (x["parts"]["gushing"] - a["parts"]["gushing"]) / a["total"]
    gain = 100 * (x["total"] / a["total"] - 1)
    return dict(gain=gain, gushing=bleed, other=gain - bleed)


def refined_files(folder, resolution=None):
    root = resolution or folder / "resolution"
    return {h: root / f"cold-2-2-{h}.csv" for h in study.PHASES}


def refine(binary, folder, resolution=None):
    """Retrospective forecasts only. Keep the original comparison immutable."""
    audit(folder)
    paths = refined_files(folder, resolution)
    output = paths[15].parent
    output.mkdir()
    records = []
    for h, path in paths.items():
        cmd = [binary, "2", "--heroes", "--cold", "--bins=2"]
        if h == 15:
            cmd.append("--execute")
        records.append(measure(cmd, path))
        study.groups(path, h, refined=True)
    with (output / "measurements.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def audit(folder, refined=False, resolution=None):
    require(refined or resolution is None, "--resolution requires --refined")
    files = [*study.FORECAST.values(), *study.REFERENCE.values()]
    records = manifest(folder, [folder / f for f in files[:-1]], files[-1])
    if refined:
        paths = refined_files(folder, resolution)
        first, last = paths.values()
        records = manifest(first.parent, [first], last.name)
    totals = []
    for h, file in study.FORECAST.items():
        frozen = study.groups(folder / file, h)
        predicted = study.groups(paths[h], h, refined=True) if refined else frozen
        observed = study.groups(folder / study.REFERENCE[h], h, True)
        for key in base.CASES:
            for flags in study.TALENTS:
                x, y = predicted[flags][key], observed[flags][key]
                require(
                    frozen[flags][key]["dps"] == y["dps"], "reference forecast changed"
                )
                expected = change(x, predicted[0, 0][key])
                baseline = observed[0, 0][key]
                control = change(y, baseline)
                lo, hi = interval(y)
                lower, upper = gain_interval(baseline, y) if any(flags) else (0.0, 0.0)
                totals.append(
                    dict(
                        health=h,
                        pair=key,
                        flags=flags,
                        dps=x["dps"],
                        simc_dps=y["total"],
                        simc_lo=lo,
                        simc_hi=hi,
                        error_pct=100 * (x["total"] / y["total"] - 1),
                        gain_pct=expected["gain"],
                        simc_gain_pct=control["gain"],
                        simc_gain_lo=lower,
                        simc_gain_hi=upper,
                        **{
                            f"{k}_error_pp": v - control[k] for k, v in expected.items()
                        },
                        **{k: x[k] for k in study.BLEED},
                        **{f"simc_{k}": y[k] for k in study.BLEED},
                    )
                )
    return records, totals


def show(records, totals):
    for record in records:
        print(record["file"], record["seconds"], "с, RSS", record["max_rss_kib"], "КиБ")
    fields = [k for k in totals[0] if k not in ("health", "pair", "flags")]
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
        for field in (
            "error_pct",
            "gain_error_pp",
            "gushing_error_pp",
            "other_error_pp",
        ):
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
    # The intervals are pointwise sampling intervals for the simulated
    # means. They are not prediction intervals for in-game DPS.
    print("branch metric inside_simc_95pct total")
    for branch in base.BRANCHES:
        group = [r for r in totals if r["pair"][1] == branch]
        inside = sum(r["simc_lo"] <= r["dps"] <= r["simc_hi"] for r in group)
        gains = [r for r in group if any(r["flags"])]
        covered = sum(
            r["simc_gain_lo"] <= r["gain_pct"] <= r["simc_gain_hi"] for r in gains
        )
        print(branch, "dps", inside, len(group))
        print(branch, "gain", covered, len(gains))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--simc", type=Path)
    parser.add_argument("--check", type=Path)
    parser.add_argument(
        "--resolution",
        type=Path,
        metavar="DIR",
        help="Separate forecast directory for --refined, default FOLDER/resolution",
    )
    parser.add_argument(
        "--refined",
        action="store_true",
        help="Reassess existing controls at rage step 2 and two weapon bins",
    )
    args = parser.parse_args()
    if args.resolution and not args.refined:
        parser.error("--resolution requires --refined")
    if args.check:
        if args.binary or args.folder or args.simc:
            parser.error("--check cannot run executables")
        folder = args.check
    else:
        if not (args.binary and args.folder):
            parser.error("provide BINARY NEW_FOLDER or --check FOLDER")
        folder = args.folder.resolve()
        if args.refined:
            if args.simc:
                parser.error("--refined does not run SimC")
            refine(args.binary.resolve(), folder, args.resolution)
        else:
            run(args.binary.resolve(), folder, (args.simc or base.SIMC).resolve())
    show(*audit(folder, args.refined, args.resolution))
