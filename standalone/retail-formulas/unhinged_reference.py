"""Native Slayer on the same weapon pair with isolated and combined hero nodes."""

import csv
from concurrent.futures import ThreadPoolExecutor
import sys
from demise_reference import actions
from rage_reference import reference

NODES = {136074: "unhinged", 123770: "opportunist", 117398: "slayers_malice"}


def talents(mask):
    args = [s for s in actions(15) if "talents=" in s]
    suffix = "".join(
        f"/{name}:1" for bit, name in enumerate(NODES.values()) if mask & (1 << bit)
    )
    return [s + suffix if s.startswith("hero_talents=") else s for s in args]


def evaluate(row):
    mask, seconds, rating = row
    return dict(
        mask=63,
        **reference(
            (seconds, rating),
            extra=talents(mask),
            seed_offset=720000 + mask * 10000,
            demise=True,
            native=True,
            unhinged=True,
        ),
        nodes=mask,
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                evaluate,
                [
                    (m, s, r)
                    for m, s in [(1, 210), (2, 210), (7, 210), (7, 95), (7, 150)]
                    for r in [0, 550]
                ],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
