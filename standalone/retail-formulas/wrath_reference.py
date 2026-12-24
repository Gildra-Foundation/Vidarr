"""Measure ranked Critical Thinking and Executioner's Wrath on a bleed build."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from bleed_reference import options as bleed_options
from rage_reference import reference


def options(rank, wrath):
    suffix = f"/critical_thinking:{rank}" if rank else ""
    if wrath:
        suffix += "/executioners_wrath:1"
    return [
        s + suffix if s.startswith("spec_talents=") else s for s in bleed_options(7)
    ]


def measure(case):
    rank, wrath, rating = case
    data = reference(
        (150, rating),
        extra=options(rank, wrath),
        seed_offset=1680000 + (rank + 3 * wrath) * 10000,
        native=True,
        demise=True,
        unhinged=True,
        euphoria=True,
        trials=5000,
    )
    return dict(
        mask=63,
        **{
            k: data[k]
            for k in (
                "seconds",
                "rating",
                "seed",
                "dps",
                "se",
                "rage",
                "rb",
                "rampage",
                "rampages",
            )
        },
        rank=rank,
        wrath=wrath,
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                measure,
                [
                    (a, b, r)
                    for a, b in [(1, 0), (2, 0), (0, 1), (2, 1)]
                    for r in (0, 550)
                ],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
