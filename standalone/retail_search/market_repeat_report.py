"""Summarize paired battles at frozen choices, including the option to keep gear."""

import argparse
import csv
import math
from pathlib import Path
from statistics import mean, stdev

SEEDS = (134189, 134201, 134213, 134227, 134239)


def summarize(rows, expected):
    result = {}
    for row in rows:
        key = row["profile"], int(row["realm"])
        if (
            key in result
            or key not in expected
            or float(row["first_delta_pp"]) != expected[key]
        ):
            raise ValueError("unexpected comparison")
        base, old, new = (
            float(row[k]) for k in ("repeat_base", "original_choice", "revised_choice")
        )
        if not all(math.isfinite(x) and x > 0 for x in (base, old, new)):
            raise ValueError("bad combat result")
        delta = 100 * (max(new, base) - max(old, base)) / base
        if not math.isclose(delta, float(row["repeat_delta_pp"]), abs_tol=1e-10):
            raise ValueError("inconsistent gain")
        result[key] = delta
    if result.keys() != expected.keys():
        raise ValueError("missing comparisons")
    return result


def report(folder, output):
    with (folder / "delta.csv").open() as f:
        expected = {
            (r["profile"], int(r["realm"])): float(r["delta_pp"])
            for r in csv.DictReader(f)
            if r["changed_job"] == "1"
        }
    if len(expected) != 4:
        raise ValueError("unexpected M64 cohort")
    samples = []
    for seed in SEEDS:
        path = folder / f"confirm-{seed}.csv"
        if seed == SEEDS[0] and not path.exists():
            path = folder / "confirm.csv"
        with path.open() as f:
            sample = summarize(csv.DictReader(f), expected)
            if sample in samples:
                raise ValueError("duplicate repeat")
            samples.append(sample)
    with output.open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "profile",
                "realm",
                "selection_pp",
                *(f"seed_{s}_pp" for s in SEEDS),
                "mean_pp",
                "sd_pp",
                "wins",
                "losses",
            ]
        )
        for key in sorted(expected):
            values = [s[key] for s in samples]
            w.writerow(
                [
                    *key,
                    expected[key],
                    *values,
                    mean(values),
                    stdev(values),
                    sum(x > 0 for x in values),
                    sum(x < 0 for x in values),
                ]
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    report(**vars(p.parse_args()))
