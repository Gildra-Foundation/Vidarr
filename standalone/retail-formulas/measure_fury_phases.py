"""Measure sensitivity to synchronized weapon phase at fixed 15% health.

The independently generated baselines and SimC outputs are used only for
comparison after every requested candidate CSV is complete.
"""

import argparse
import csv
from pathlib import Path
from hashlib import sha256
from math import isfinite
from statistics import mean

from check_rotation_report import audit, cases, require, rows
from measure_fury_rotation import measure
from verify_fury_rotation import CASES, predictions

BINS = (1, 2, 3, 6, 12)


def index(path):
    with path.open() as stream:
        return {(r["profile"], r["branch"]): r for r in csv.DictReader(stream)}


def run(binary, folder):
    folder.mkdir(parents=True, exist_ok=False)
    measurements = []
    for n in BINS:
        path = folder / f"phase-{n}.csv"
        measurements.append(measure([binary, "1", "--execute", f"--bins={n}"], path))
        with path.open() as stream:
            predictions(stream, execute=True)
    with (folder / "measurements.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=measurements[0].keys(), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(measurements)


def compare(folder, baseline):
    audit(baseline)
    reference = index(baseline / "execute-reference.csv")
    require(
        (folder / "phase-1.csv").read_bytes()
        == (baseline / "execute-1.csv").read_bytes(),
        "changed single-bin predictions",
    )
    manifest = list(
        rows(
            (folder / "measurements.csv").read_bytes(),
            "measurements",
            {"file", "seconds", "max_rss_kib", "sha256"},
        )
    )
    print(
        "Число интервалов, секунды, RSS в КиБ, средний модуль и отдельные ошибки DPS в процентах"
    )
    print("Порядок профилей", " ".join("/".join(pair) for pair in CASES))
    for n, result in zip(BINS, manifest, strict=True):
        name = f"phase-{n}.csv"
        data = (folder / name).read_bytes()
        seconds = float(result["seconds"])
        rss = int(result["max_rss_kib"])
        require(
            result["file"] == name and result["sha256"] == sha256(data).hexdigest(),
            f"{name} manifest mismatch",
        )
        require(isfinite(seconds) and seconds > 0 and rss > 0, f"{name} invalid timing")
        cases("execute-1.csv", data, n)
        model = index(folder / name)
        errors = [
            100 * (float(model[p]["dps"]) / float(reference[p]["simc_dps"]) - 1)
            for p in CASES
        ]
        print(
            n,
            f"{seconds:.3f}",
            rss,
            f"{mean(map(abs,errors)):.4f}",
            *(f"{e:+.4f}" for e in errors),
        )
        print(
            "Rampage за 1000 с",
            *(f"{1000*float(model[p]['rampage_per_s']):.5f}" for p in CASES),
        )
    print(
        "Rampage за 1000 с в SimC",
        *(f"{1000*float(reference[p]['simc_rampage_per_s']):.5f}" for p in CASES),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("baseline", type=Path, help="frozen --execute measurements")
    parser.add_argument(
        "--binary",
        type=Path,
        help="generate a new measurement folder before comparison",
    )
    args = parser.parse_args()
    if args.binary:
        run(args.binary.resolve(), args.folder.resolve())
    compare(args.folder, args.baseline)
