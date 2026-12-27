"""Measure the ranking and gain errors of longer Rust fights on unchanged M96 baskets."""

import argparse
from pathlib import Path
from statistics import mean

from .fury90_basket_repeat import SEED, load, report
from .fury90_joint_audit import read
from .fury90_pair_check import direct
from .fury90_picker import flatten, shortlist, ratios
from .fury_report import write


def run(root, folder, repeat, out, rust, workers=6):
    out.mkdir()
    groups, ranks, first = load(root, folder)
    jobs = flatten(groups)
    predicted = direct(out, jobs, rust, workers, 2000)
    top = shortlist(groups, predicted, 5)
    for (scope, k), r in ranks.items():
        r["new_rank"] = list(top[scope]).index(k) + 1 if k in top[scope] else ""
    second = read(repeat / "native/scores.jsonl", 2000, SEED)
    ratios(jobs, second)
    rows = []
    for row in report(groups, ranks, first, second):
        if row["method"] == "new":
            row["method"] = "rust_2000"
            rows.append(row)
    write(out / "precision.csv", rows)
    short = {k: float(v["rust_pp"]) for (_, k), v in ranks.items()}
    for n, source in (
        (500, short),
        (2000, {k: 100 * (v / predicted[()] - 1) for k, v in predicted.items()}),
    ):
        errors = [
            abs(
                source[k]
                - 100
                * (
                    (first[k]["dps"] + second[k]["dps"])
                    / (first[()]["dps"] + second[()]["dps"])
                    - 1
                )
            )
            for k in jobs
        ]
        print(n, len(jobs), mean(errors), max(errors))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "repeat", "out", "rust"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
