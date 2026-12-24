"""Generate SimC talent exports and independent targets for the Rust import path."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from berserk_reference import options as berserk_options
from rage_reference import reference


def options(spite, cruelty, deft, mid):
    suffix = "".join(
        f"/{k}:{v}"
        for k, v in [("spite", spite), ("cruelty", cruelty), ("deft_experience", deft)]
        if v
    )
    tree = []
    for line in berserk_options(4):
        if line.startswith("spec_talents="):
            line = line.replace("/cruelty:2/spite:2/deft_experience:2", "") + suffix
            if mid:
                line += "/112263:1/112264:1"
        if mid and line.startswith("hero_talents="):
            line += "/117392:1/117410:1/136075:1"
        if line.startswith("class_talents="):
            if mid in (2, 4):
                line += "/112185:1"
            if mid in (3, 4):
                line += "/134032:1"
        tree.append(line)
    return tree


def measure(case):
    (spite, cruelty, deft, mid), rating = case
    tree = options(spite, cruelty, deft, mid)
    seed = 3800000 + (spite * 9 + cruelty * 3 + deft) * 10000
    if mid > 1:
        seed += mid * 100000
    data = reference(
        (150, rating),
        extra=tree,
        seed_offset=seed,
        native=True,
        demise=True,
        unhinged=True,
        euphoria=True,
        export_talents=True,
        trials=5000,
    )
    return dict(
        spite=spite,
        cruelty=cruelty,
        deft=deft,
        mid=mid,
        **{
            k: data[k]
            for k in (
                "seconds",
                "rating",
                "seed",
                "dps",
                "se",
                "enrage",
                "rage",
                "executioner",
                "reck",
                "talents",
            )
        },
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                measure,
                [
                    (a, r)
                    for a in [
                        (2, 2, 0, 0),
                        (2, 2, 1, 0),
                        (1, 1, 1, 0),
                        (0, 0, 0, 0),
                        (2, 2, 0, 1),
                        (2, 2, 0, 2),
                        (2, 2, 0, 3),
                        (2, 2, 0, 4),
                    ]
                    for r in (0, 550)
                ],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
