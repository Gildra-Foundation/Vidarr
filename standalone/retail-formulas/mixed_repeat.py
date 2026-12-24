"""Measure finalist variability at fixed gear, order and model predictions."""

import argparse
from statistics import median
import mixed_search as x

# Each repetition reserves ten disjoint streams including possible retries.
STRIDE = 10 * (x.LOOKS[-1] // x.BLOCK)
FIRST = 160000000
REPEATS = 4


def repeat(build, sim=None):
    screen = x.load_screen(build, "model")
    if len({screen["grid"][k][2] for k in screen["shortlist"]}) < 2:
        raise ValueError("This experiment requires distinct haste ratings")
    rows = []
    for i in range(REPEATS):
        start = FIRST + (("resets", "fire_aim").index(build) * REPEATS + i) * STRIDE
        file = x.path(build, "model", f"repeat_{i}")
        row = x.check_final(screen, build, start, file, sim)
        f = row["final"]
        print(
            build,
            start,
            f["seconds"],
            f["fights"],
            row["discarded"],
            f["remaining"],
            flush=True,
        )
        rows.append(row)
    times = [r["final"]["seconds"] for r in rows]
    print(build, "min/median/max seconds", min(times), median(times), max(times))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim", nargs="?")
    parser.add_argument("--build", choices=["resets", "fire_aim"], default="resets")
    args = parser.parse_args()
    repeat(args.build, args.sim)
