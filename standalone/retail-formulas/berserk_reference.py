"""SimC controls for all legal prefixes of the Rampaging Berserker node."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from wrath_reference import options as wrath_options
from rage_reference import reference


def ranks(points):
    if points not in range(1, 5):
        raise ValueError(points)
    nodes = [(137004, 1)]
    if points > 1:
        nodes.append((137003, min(2, points - 1)))
    if points == 4:
        nodes.append((137002, 1))
    return nodes


def options(points):
    suffix = "".join(f"/{k}:{v}" for k, v in ranks(points))
    return [
        s + suffix if s.startswith("spec_talents=") else s for s in wrath_options(2, 1)
    ]


def measure(case):
    points, seconds, rating = case
    data = reference(
        (seconds, rating),
        extra=options(points),
        seed_offset=2310000 + points * 10000,
        native=True,
        demise=True,
        unhinged=True,
        euphoria=True,
        resources=True,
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
                "auto",
                "rampage",
                "rampages",
                "berserk",
                "reck",
                "refunds",
            )
        },
        points=points,
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                measure,
                [
                    (a, s, r)
                    for a, s in [
                        (1, 150),
                        (2, 150),
                        (3, 150),
                        (4, 95),
                        (4, 150),
                        (4, 210),
                    ]
                    for r in (0, 550)
                ],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
