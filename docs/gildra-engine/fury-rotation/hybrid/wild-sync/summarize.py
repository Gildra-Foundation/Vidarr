"""Paired changes on every predeclared seed of the charge deadline study."""

import csv
import math
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "charge-deadline"))
from check import GEAR, PROFILES, read


def summarize(after):
    before = read(HERE.parent / "charge-deadline/after.csv")
    print(
        "profile,gear,groups,changed,mean_dps_change,max_abs_dps_change,max_abs_pct,paired_256_mean,paired_256_se"
    )
    for actor in PROFILES:
        for gear in GEAR:
            cells = []
            for key, row in before.items():
                if key[:2] != (actor, gear):
                    continue
                prev = float(row["dps"])
                delta = float(after[key]["dps"]) - prev
                cells.append((delta, key[-1], 100 * delta / prev))
            total = sum(n for _, n, _ in cells)
            differences = [d for d, n, _ in cells if n == 256]
            print(
                actor,
                gear,
                total,
                sum(d != 0 for d, _, _ in cells),
                f"{math.fsum(d*n for d,n,_ in cells)/total:+.9f}",
                f"{max(abs(d) for d,_,_ in cells):.9f}",
                f"{max(abs(r) for _,_,r in cells):.9f}",
                f"{statistics.mean(differences):+.9f}",
                f"{statistics.stdev(differences)/math.sqrt(len(differences)):.9f}",
                sep=",",
            )


if __name__ == "__main__":
    summarize(read(Path(sys.argv[1])))
