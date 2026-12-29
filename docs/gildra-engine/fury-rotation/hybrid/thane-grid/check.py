"""Check both paired estimates of each build against a single four-way solve."""

import csv
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
CHOICES = (112284, 112285)
LIGHTNING = (118833, 117394)
RUNS = ((640321, 4096), (8493277, 8192))


def rows(name):
    with (HERE / name).open() as f:
        yield from csv.DictReader(f, delimiter="\t")


def key(row):
    return row["control"], int(row["seed"]), int(row["groups"])


def check():
    profiles = ("Mid1", "Mid2")
    states = {}
    for row in rows("details.tsv"):
        choice, lightning = int(row["choice"]), int(row["lightning"])
        k = (*key(row), choice, lightning)
        if (
            k in states
            or not 0 < float(row["avatar_s"]) <= 120
            or float(row["avatar_casts"]) != (3 if choice == CHOICES[1] else 0)
            or float(row["bladestorm_casts"]) != 0
            or not all(
                0 < float(row[field]) < math.inf
                for field in ("se", "blast_casts", "lightning_dps", "dps")
            )
        ):
            raise ValueError(k)
        states[k] = float(row["dps"])
    edges = {}
    for row in rows("gains.tsv"):
        fixed, a, b = (int(row[x]) for x in ("fixed", "from", "to"))
        k = (*key(row), fixed)
        change = LIGHTNING if fixed in CHOICES else CHOICES
        if k in edges or (a, b) != change:
            raise ValueError(k)

        def lookup(entry):
            pair = (fixed, entry) if fixed in CHOICES else (entry, fixed)
            return states[(*key(row), *pair)]

        gain, se = float(row["gain_pct"]), float(row["se_pp"])
        if (
            lookup(a) != float(row["base_dps"])
            or lookup(b) != float(row["dps"])
            or not math.isclose(
                gain, 100 * (lookup(b) / lookup(a) - 1), abs_tol=1e-8, rel_tol=0
            )
            or not 0 < se < math.inf
        ):
            raise ValueError(k)
        edges[k] = (gain, se)
    if len(edges) != 16 or len(states) != 16:
        raise ValueError("matrix size")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("control fixed gain_pct se_pp abs_diff_pp diff_over_se".split())
    for profile in profiles:
        for fixed in CHOICES + LIGHTNING:
            (g0, s0), (g, s) = (edges[profile, *run, fixed] for run in RUNS)
            diff = abs(g - g0)
            writer.writerow([profile, fixed, g, s, diff, diff / math.hypot(s, s0)])


if __name__ == "__main__":
    check()
