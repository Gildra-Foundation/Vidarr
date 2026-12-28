"""Measure one prebuilt fury_hybrid process. The output folder must be new.

Arguments after BINARY NEW_FOLDER follow the Rust example in order.
The launcher only records stdout, elapsed time, peak RSS and the CSV digest.
"""

import argparse
import csv
from pathlib import Path
import subprocess
import sys

from measure_process import measure


def run(binary, folder, workers, seed, batches, warmup, cycles):
    if not sys.platform.startswith("linux"):
        raise ValueError("peak RSS in KiB requires Linux")
    if not 1 <= workers <= 8 or not 0 <= seed < 2**64:
        raise ValueError("expected 1..8 workers and an unsigned 64-bit seed")
    if not 2 <= batches < 2**32 or min(warmup, cycles) < 1:
        raise ValueError(
            "expected 2..4294967295 batches and positive warmup and cycles"
        )
    folder.mkdir(parents=True, exist_ok=False)
    # measure changes the working directory for the child process.
    command = [binary.resolve(), *map(str, (workers, seed, batches, warmup, cycles))]
    record = measure(command, folder / "hybrid.csv")
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=record, lineterminator="\n")
        writer.writeheader()
        writer.writerow(record)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("folder", type=Path)
    defaults = dict(workers=1, seed=908173, batches=32, warmup=4, cycles=64)
    for name, value in defaults.items():
        parser.add_argument(
            name, type=int, nargs="?", default=value, help=f"default {value}"
        )
    args = parser.parse_args(argv)
    try:
        record = run(**vars(args))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    print(*(f"{k}={getattr(args,k)}" for k in defaults))
    print(record["file"], record["seconds"], "s", record["max_rss_kib"], "KiB")


if __name__ == "__main__":
    main()
