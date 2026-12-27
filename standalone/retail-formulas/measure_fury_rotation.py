"""Measure standalone predictions in fresh processes and verify them separately.

Linux wait4 reports the process tree's maximum RSS (not a sum). The reference
runner executes one SimC child at a time. Neither input generation nor scoring
can see any reference output: save every prediction before running verification.
"""

import argparse
import csv
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from verify_fury_rotation import SIMC, predictions


def measure(command, output):
    with TemporaryDirectory() as work, output.open("xb") as results:
        start = perf_counter()
        with subprocess.Popen(command, cwd=work, stdout=results) as proc:
            _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
            elapsed = perf_counter() - start
            if proc.returncode:
                raise subprocess.CalledProcessError(proc.returncode, command)
    return dict(
        file=output.name,
        seconds=f"{elapsed:.6f}",
        max_rss_kib=usage.ru_maxrss,
        sha256=sha256(output.read_bytes()).hexdigest(),
    )


def run(binary, simc, folder, execute=False, heroes=False):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("RSS units for this measurement require Linux")
    if heroes and not execute:
        raise ValueError("the default series already includes heroes")
    folder.mkdir(parents=True, exist_ok=False)
    measurements = []
    controls = []
    batches = [("base", ["exact", "5", "2", "1"], []), ("heroes", ["5"], ["--heroes"])]
    if execute:
        flags = ["--heroes", "--execute"] if heroes else ["--execute"]
        label = "heroes-execute" if heroes else "execute"
        batches = [(label, ["5", "1"], flags)]
    for label, grids, flags in batches:
        for grid in grids:
            path = folder / f"{label}-{grid}.csv"
            measurements.append(measure([binary, grid, *flags], path))
            with path.open() as stream:
                predictions(stream, "--heroes" in flags, execute)
        controls.append((label, flags, path))
    verifier = Path(__file__).with_name("verify_fury_rotation.py").resolve()
    for label, flags, path in controls:
        command = [sys.executable, "-B", verifier, "--simc", simc, *flags, path]
        measurements.append(measure(command, folder / f"{label}-reference.csv"))
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.DictWriter(
            out, fieldnames=measurements[0].keys(), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(measurements)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="release example fury_rotation")
    parser.add_argument("output", type=Path, help="new directory for this measurement")
    parser.add_argument("--simc", type=Path, default=SIMC)
    parser.add_argument(
        "--execute", action="store_true", help="Measure only the 15%% health phase"
    )
    parser.add_argument(
        "--heroes",
        action="store_true",
        help="With --execute, enable hero talents at 15%% health",
    )
    args = parser.parse_args()
    if args.heroes and not args.execute:
        parser.error(
            "--heroes requires --execute. The default series already includes heroes"
        )
    run(
        args.binary.resolve(),
        args.simc.resolve(),
        args.output.resolve(),
        args.execute,
        args.heroes,
    )
