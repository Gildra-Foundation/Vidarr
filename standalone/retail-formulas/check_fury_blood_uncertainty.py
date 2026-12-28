"""Pointwise sampling intervals for the means from the 300-iteration M70 controls.

These intervals describe a finite SimC sample only. The two sides of a
talent comparison reuse the same seed. Bound the ratio by two simultaneous
marginal intervals rather than assuming independent observations.
"""

import argparse
import csv
from math import isfinite
from pathlib import Path
from statistics import mean

from check_rotation_report import require
import measure_fury_blood as study
import verify_fury_blood as controls


def interval(row, critical=1.968):
    # Student quantile at 0.975 with 299 df, rounded up.
    m, se = float(row["simc_dps"]), float(row["simc_se"])
    require(int(row["n"]) == 300, "different sample size")
    require(
        isfinite(m) and isfinite(se) and 0 <= critical * se < m,
        "invalid SimC mean or SE",
    )
    return m - critical * se, m + critical * se


def gain_interval(before, after):
    # Bonferroni for this pair only. t(299, 0.9875) < 2.254.
    lo, hi = interval(before, 2.254)
    a, b = interval(after, 2.254)
    return 100 * (a / hi - 1), 100 * (b / lo - 1)


def report(folder):
    study.audit(folder)
    for branch in ("slayer", "thane"):
        rows = []
        gains = []
        for health, file in controls.REFERENCE.items():
            with (folder / file).open() as f:
                block = {
                    (r["profile"], *(int(r[k]) for k in controls.FLAGS)): r
                    for r in csv.DictReader(f)
                    if r["branch"] == branch
                }
            for (p, drink, scent), row in block.items():
                lo, hi = interval(row)
                x, m = float(row["dps"]), float(row["simc_dps"])
                delta = 100 * (x / m - 1)
                rows.append((delta, 50 * (hi - lo) / m, lo <= x <= hi))
                print(
                    branch,
                    health,
                    p,
                    drink,
                    scent,
                    "Rust",
                    round(x, 2),
                    "M70",
                    round(m, 2),
                    "CI95",
                    round(lo, 2),
                    round(hi, 2),
                )
                if drink or scent:
                    base = block[p, 0, 0]
                    lower, upper = gain_interval(base, row)
                    gain = 100 * (x / float(base["dps"]) - 1)
                    gains.append((lower <= gain <= upper, (upper - lower) * 0.5))
        gaps, half, inside = zip(*rows)
        print(
            branch,
            "mean_abs_pct",
            mean(map(abs, gaps)),
            "CI95_half_pct",
            min(half),
            max(half),
            "inside",
            sum(inside),
            len(rows),
            "above",
            sum(d > h for d, h in zip(gaps, half)),
        )
        print(
            branch,
            "paired_gain_inside",
            sum(g[0] for g in gains),
            len(gains),
            "conservative_half_pp",
            min(g[1] for g in gains),
            max(g[1] for g in gains),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    report(parser.parse_args().folder)
