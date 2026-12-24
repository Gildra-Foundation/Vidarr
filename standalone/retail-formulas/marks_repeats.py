"""Measure sensitivity to model seeds against unchanged Sentinel controls."""

import csv
from pathlib import Path
import statistics
import subprocess

from marks_batch import BUILDS

ROOT = Path(__file__).resolve().parent
FIELDS = "agility weapon_sum crit haste mastery versatility".split()


def compare(build, rows, seed):
    result = subprocess.run(
        [
            ROOT / "target/release/examples/marks_search",
            BUILDS[build],
            "20000",
            str(seed),
        ],
        input="".join(" ".join(row[k] for k in FIELDS) + "\n" for row in rows),
        check=True,
        text=True,
        capture_output=True,
    )
    errors = []
    for line, row in zip(result.stdout.splitlines(), rows, strict=True):
        dps, _, count = line.split()
        if count != row["n"]:
            raise ValueError("trial count mismatch")
        errors.append(100 * (float(dps) / float(row["dps"]) - 1))
    return statistics.mean(errors), max(map(abs, errors))


def main():
    groups = {}
    for filename in ("volume.csv", "finish.csv"):
        with (ROOT / "tests" / filename).open() as f:
            for row in csv.DictReader(f):
                groups.setdefault(row["build"], []).append(row)
    print("build seed signed_mean_pct max_abs_pct")
    for i, (build, rows) in enumerate(groups.items()):
        for seed in (80500000, 274000000 + 2 * i, 274000001 + 2 * i):
            print(build, seed, *compare(build, rows, seed), flush=True)


if __name__ == "__main__":
    main()
