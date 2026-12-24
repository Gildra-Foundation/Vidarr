"""Measure rage capacity, overflow and refunds with each class talent toggled."""

import csv
from concurrent.futures import ThreadPoolExecutor
import sys
from unhinged_reference import talents
from rage_reference import reference


def measure(case):
    mask, rating = case
    suffix = "".join(
        "/" + name + ":1"
        for bit, name in enumerate(["overwhelming_rage", "frothing_berserker"])
        if mask & (1 << bit)
    )
    opts = [s + suffix if s.startswith("class_talents=") else s for s in talents(7)]
    data = reference(
        (150, rating),
        extra=opts,
        seed_offset=920000 + mask * 10000,
        native=True,
        demise=True,
        unhinged=True,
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
                "rampages",
                "cap",
                "overflow",
                "refunds",
            )
        },
        nodes=mask
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(measure, [(m, r) for m in range(4) for r in (0, 550)]))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
