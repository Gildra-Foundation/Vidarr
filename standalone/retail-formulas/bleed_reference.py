"""SimC controls for periodic damage and Cold Steel rage."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from frenzy_reference import surge_options
from rage_reference import reference


def measure(case):
    mask, seconds, rating = case
    suffix = "".join(
        "/" + name + ":1"
        for i, name in enumerate(("cold_steel_hot_blood", "bloodborne", "deep_wounds"))
        if mask & (1 << i)
    )
    opts = [
        s + suffix if s.startswith("spec_talents=") else s for s in surge_options(7)
    ]
    data = reference(
        (seconds, rating),
        extra=opts,
        seed_offset=1480000 + mask * 10000,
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
                "gushing_wound",
                "deep_wounds",
                "bloodbath_dot",
            )
        },
        nodes=mask
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                measure,
                [
                    (m, s, r)
                    for m, s in [
                        (1, 150),
                        (2, 150),
                        (4, 150),
                        (7, 95),
                        (7, 150),
                        (7, 210),
                    ]
                    for r in (0, 550)
                ],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
