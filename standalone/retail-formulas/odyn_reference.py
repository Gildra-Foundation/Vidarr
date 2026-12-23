"""Odyn's Fury within the restricted Slayer list, no tier bonus."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from execute_reference import build, priorities
from rage_reference import reference


def evaluate(case):
    mask, seconds, rating = case
    return dict(
        mask=mask,
        **reference(
            (seconds, rating),
            extra=[build(mask) + "/odyns_fury:1", *priorities(True, True, True)],
            seed_offset=200000 + mask * 1000,
        ),
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(
                evaluate,
                [(m, s, r) for m in [31, 63] for s in [95, 180] for r in [0, 550]],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
