"""Reproduce the two frozen 16-case CSV files in fresh Rust processes.

Alternate independent and shared solves under the same binary. No M70
process and no persistent data cache. Only process timings and digests
are kept after each row matches its frozen output byte for byte.
"""

import argparse
import csv
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

from check_rotation_report import DEFAULT, number, require, rows
from measure_fury_rotation import measure
from measure_fury_strike_passives import FORECAST, audit as verify_control

FOLDER = DEFAULT / "strike-passives"
FIELDS = ["round", "mode", "file", "seconds", "max_rss_kib", "sha256"]


def order():
    for trial in range(1, 5):
        modes = ("full", "shared")
        for mode in modes if trial % 2 else modes[::-1]:
            for health, file in FORECAST.items():
                yield trial, mode, health, file


def run(binary, path):
    require(sys.platform.startswith("linux"), "Linux RSS required")
    with path.open("x", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for trial, mode, h, file in order():
            cmd = [binary, "5", "--heroes", "--strike-passives"]
            if mode == "shared":
                cmd.append("--shared")
            if h == 15:
                cmd.append("--execute")
            with TemporaryDirectory() as work:
                record = measure(cmd, Path(work) / file)
            writer.writerow(dict(round=trial, mode=mode, **record))
            out.flush()


def audit(folder, path):
    records, _ = verify_control(folder)
    digests = {r["file"]: r["sha256"] for r in records}
    times = {}
    peaks = {}
    for (trial, mode, _, file), row in zip(
        order(), rows(path.read_bytes(), path.name, set(FIELDS)), strict=True
    ):
        require(
            (row["round"], row["mode"], row["file"]) == (str(trial), mode, file),
            "trial order",
        )
        require(row["sha256"] == digests[file], f"changed forecasts in {mode} {file}")
        t = number(row["seconds"], file)
        rss = int(row["max_rss_kib"])
        require(t > 0 and rss > 0, "invalid time or RSS")
        key = (mode, trial)
        times[key] = times.get(key, 0.0) + t
        peaks[mode] = max(peaks.get(mode, 0), rss)
    return {
        mode: ([t for (m, _), t in times.items() if m == mode], peak)
        for mode, peak in peaks.items()
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--run", type=Path)
    args = parser.parse_args()
    if bool(args.binary) != bool(args.run):
        parser.error("--run and --binary must be used together")
    if args.run:
        run(args.binary.resolve(), args.run)
    values = audit(args.folder, args.run or args.folder / "reuse/measurements.csv")
    for mode, (ts, rss) in values.items():
        print(
            mode,
            *(f"{t:.6f}" for t in ts),
            f"медиана {median(ts):.6f} с, пик RSS {rss} КиБ",
        )
    print(
        f"Ускорение по медианам {median(values['full'][0])/median(values['shared'][0]):.4f}×"
    )
