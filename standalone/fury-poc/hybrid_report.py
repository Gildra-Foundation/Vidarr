"""Audit all shortlist decisions and export the union of each pair of top fives."""

import csv
import json
from math import hypot, isclose, isfinite
from pathlib import Path

from hybrid import K, PROFILES, top
from sweep import grid


def audit(run, indices, offset):
    scores, final = run["scores"], run["final"]
    if set(scores) != set(indices) or len(indices) != 117:
        raise ValueError("Incomplete screening")
    if run["shortlist"] != top(scores) or set(final) != set(top(scores)):
        raise ValueError("Unexpected finalists")
    if run["winner"] != top(final)[0]:
        raise ValueError("Wrong final winner")
    for data, seed, n in [(scores, offset, 400), (final, 6400000, 2500)]:
        for name, row in data.items():
            if row["n"] != n or row["seed"] != seed + indices[name]:
                raise ValueError(name)
            if not (
                isfinite(row["dps"])
                and row["dps"] > 0
                and isfinite(row["se"])
                and row["se"] >= 0
            ):
                raise ValueError(name)
    if not isclose(run["total_seconds"], run["screen_seconds"] + run["final_seconds"]):
        raise ValueError("Inconsistent elapsed time")


def report(name, runs, indices):
    h, f = runs["hybrid"], runs["full"]
    audit(h, indices, 6200000)
    audit(f, indices, 6300000)
    common = set(h["final"]) & set(f["final"])
    for k in common:
        if h["final"][k] != f["final"][k]:
            raise ValueError("Different SimC results for matching seed: " + k)
    union = {**h["final"], **f["final"]}
    a, b = top(union)[:2]
    gap = union[a]["dps"] - union[b]["dps"]
    half = 1.96 * hypot(union[a]["se"], union[b]["se"])
    print(
        name,
        "common",
        len(common),
        "of",
        K,
        "screen leaders",
        h["shortlist"][0],
        f["shortlist"][0],
    )
    print(
        "final",
        h["winner"],
        f["winner"],
        "union gap",
        round(gap, 2),
        "+/-",
        round(half, 2),
    )
    print(
        "time",
        *(
            round(x[t + "_seconds"], 3)
            for x in [h, f]
            for t in ["screen", "final", "total"]
        ),
        "speedup",
        round(f["total_seconds"] / h["total_seconds"], 2),
    )
    ranks = [
        sorted(r["scores"], key=lambda k: (-r["scores"][k]["dps"], k)) for r in (h, f)
    ]
    for k in sorted(union, key=lambda k: (-union[k]["dps"], k)):
        yield dict(
            profile=name,
            loadout=k,
            rust_rank=ranks[0].index(k) + 1,
            simc_rank=ranks[1].index(k) + 1,
            rust_screen=round(h["scores"][k]["dps"], 3),
            simc_screen=round(f["scores"][k]["dps"], 3),
            final_simc=round(union[k]["dps"], 3),
            ci95=round(1.96 * union[k]["se"], 3),
            hybrid_winner=k == h["winner"],
            full_winner=k == f["winner"],
        )


def main():
    keys = list(dict(grid()))
    total = {"hybrid": 0, "full": 0}
    rows = []
    for name in PROFILES:
        indices = {k: i for i, k in enumerate(keys) if k.startswith(name + "-")}
        runs = json.loads(Path(f"hybrid_{name}.json").read_text())
        rows.extend(report(name, runs, indices))
        for mode in total:
            total[mode] += runs[mode]["total_seconds"]
    with Path("hybrid.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(
        total,
        "speedup",
        total["full"] / total["hybrid"],
        "saved",
        1 - total["hybrid"] / total["full"],
    )


if __name__ == "__main__":
    main()
