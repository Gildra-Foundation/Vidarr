"""Measure the post-Bladestorm haste window at two gear levels."""

import csv
from concurrent.futures import ThreadPoolExecutor
import sys
from unhinged_reference import talents
from rage_reference import reference


def measure(case):
    opts = [
        s + "/violent_euphoria:1" if s.startswith("hero_talents=") else s
        for s in talents(7)
    ]
    data = reference(
        case,
        extra=opts,
        seed_offset=1040000,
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
                "rampages",
                "auto",
                "euphoria",
                "regular_bt",
                "regular_bb",
                "raging",
                "crushing",
            )
        }
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(measure, [(s, r) for s in (95, 210) for r in (0, 550)]))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
