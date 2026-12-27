"""M86. Paired inference across independent seed batches, never across realms."""

import argparse
from itertools import combinations
import json
from math import inf, sqrt
from pathlib import Path
from statistics import mean, stdev

from .fury90_audit import read_scores
from .fury90_paired import LEADERS, N, SEEDS, receipts
from .fury_report import write

# Student t, df=23. qt(1-0.05/2,23) and qt(1-0.05/(2*24),23)
# Bonferroni covers 12 unique paired contrasts in two units (DPS and pp).
POINTWISE = 2.068657610419045
SIMULTANEOUS = 3.468194410696469
BASE = "equipped"


def batch(scores, seed, actors):
    if set(scores) != set(actors.values()):
        raise ValueError("incomplete paired batch")
    values = {}
    for name, cmd in actors.items():
        row = scores[cmd]
        if (
            row["seed"] != seed
            or row["n"] != N
            or row["base"] != scores[()]["dps"]
            or not 0 < row["dps"] < inf
            or not 0 <= row["se"] < inf
            or row["levels"] != ([321, 292, 295] if cmd else [])
        ):
            raise ValueError("unmatched paired control")
        values[name] = row["dps"]
        values[f"se_{name}"] = row["se"]
    return values


def interval(samples, unit):
    point = mean(samples)
    se = stdev(samples) / sqrt(len(samples))
    return {
        f"delta_{unit}": point,
        f"se_{unit}": se,
        f"low95_{unit}": point - POINTWISE * se,
        f"high95_{unit}": point + POINTWISE * se,
        f"family_low95_{unit}": point - SIMULTANEOUS * se,
        f"family_high95_{unit}": point + SIMULTANEOUS * se,
    }


def comparisons(rows, prices):
    if (
        len(rows) != len(set(SEEDS))
        or len(rows) != 24
        or {r["seed"] for r in rows} != set(SEEDS)
        or sum(len(v) * (len(v) + 1) for v in LEADERS.values()) != 24
    ):
        raise ValueError("wrong sample size or contrast family")
    result = []
    for region, names in LEADERS.items():
        for anchor, name in combinations((BASE, *names), 2):
            costs = {}
            for snapshot, catalog in sorted(prices.items()):
                available = {BASE: 0, **catalog}
                if name in available and anchor in available:
                    costs[snapshot] = available[name] - available[anchor]
                else:
                    costs[snapshot] = ""
            if not any(cost != "" for cost in costs.values()):
                raise ValueError("no common snapshot")
            delta = [r[name] - r[anchor] for r in rows]
            pp = [100 * d / row[BASE] for d, row in zip(delta, rows, strict=True)]
            result.append(
                dict(
                    region=region,
                    id=name,
                    against=anchor,
                    positive_batches=sum(d > 0 for d in delta),
                    **interval(delta, "dps"),
                    **interval(pp, "pp"),
                    **costs,
                )
            )
    return result


def report(root, out, docs):
    jobs, prices = receipts(root)
    actors = {BASE: (), **{k: cmd for k, (cmd, _) in jobs.items()}}
    timing = json.loads((out / "timing.json").read_text())
    rows = []
    for seed in SEEDS:
        scores = read_scores(out / str(seed) / "scores.jsonl")
        rows.append(
            dict(
                seed=seed,
                n=N,
                seconds=timing["batches"][str(seed)],
                **batch(scores, seed, actors),
            )
        )
    summary = comparisons(rows, prices)
    write(docs / "fury90-paired-seeds-m86.csv", rows)
    write(
        docs / "fury90-paired-m86.csv",
        [
            {k: round(v, 7) if isinstance(v, float) else v for k, v in row.items()}
            for row in summary
        ],
    )
    print(
        f'{timing["workers"]} workers, setup {timing["setup"]:.3f}s, wall {timing["wall"]:.3f}s'
    )
    for actor in actors:
        print(actor, f"{mean(row[actor] for row in rows):.3f}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out", "docs"):
        p.add_argument(name, type=Path)
    report(**vars(p.parse_args()))
