"""Reproduce the charge and proc cases from the pinned Fury control."""

import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from rage_reference import reference

BASE = next(
    line
    for line in Path("tests/rage.simc").read_text().splitlines()
    if line.startswith("spec_talents=")
)
ENTRIES = {
    112259: "improved_raging_blow",
    112255: "wrath_and_fury",
    112276: "hack_and_slash",
}


def talents(mask):
    return BASE + "".join(
        f"/{name}:1" for j, name in enumerate(ENTRIES.values()) if mask & (1 << j)
    )


def evaluate(case):
    mask, rating = case
    return dict(
        mask=mask,
        **reference(
            (180, rating), extra=[talents(mask)], seed_offset=10000 + mask * 1000
        ),
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(
                evaluate, [(mask, r) for mask in [1, 3, 4, 5, 7] for r in [0, 550]]
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
