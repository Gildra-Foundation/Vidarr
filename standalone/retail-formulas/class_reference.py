"""SimC controls for the additional MID1/MID2 warrior class nodes."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from imported_reference import options
from rage_reference import reference

UTILITY = (
    112183,
    112188,
    112190,
    112206,
    112208,
    112210,
    112217,
    112219,
    112238,
    112249,
    112253,
    134225,
    136627,
    136626,
    137472,
)
SINGLE = (112209, 118850, 134031, 134033)
DOUBLE = (112224, 112233, 112235, 112240, 112248)


def nodes(case):
    if case == "utility":
        return [(i, 1) for i in UTILITY]
    if case in ("all", "first"):
        return [(i, 1) for i in UTILITY + SINGLE] + [
            (i, 1 if case == "first" else 2) for i in DOUBLE
        ]
    if case == "armor":
        return [(112233, 2), (112235, 2)]
    key = int(case)
    return [(key, 2 if key in DOUBLE else 1)]


def measure(pair):
    (index, case), rating, armor = pair
    suffix = "".join(f"/{i}:{r}" for i, r in nodes(case))
    tree = [
        line + suffix if line.startswith("class_talents=") else line
        for line in options(2, 2, 0, 4)
    ]
    d = reference(
        (150, rating),
        extra=tree + [f"gear_armor={armor}"],
        seed_offset=5300000 + index * 10000 + armor,
        native=True,
        demise=True,
        unhinged=True,
        euphoria=True,
        export_talents=True,
        trials=5000,
    )
    return dict(
        case=case,
        armor=armor,
        **{
            k: d[k]
            for k in (
                "seconds",
                "rating",
                "seed",
                "dps",
                "se",
                "rage",
                "auto",
                "swings",
                "wild",
                "rb",
                "execute_mh",
                "execute_oh",
                "rampage",
                "rend",
                "talents",
            )
        },
    )


if __name__ == "__main__":
    cases = [
        "utility",
        "112240",
        "112248",
        "112209",
        "118850",
        "134031",
        "134033",
        "armor",
        "112224",
        "first",
        "all",
    ]
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(
            measure,
            [
                (item, r, a)
                for item in enumerate(cases)
                for a in ((0, 1001) if item[1] in ("armor", "first", "all") else (0,))
                for r in (0, 550)
            ],
        ):
            if row["case"] == "utility" and row["rating"] == 0:
                writer = csv.DictWriter(
                    sys.stdout, fieldnames=row.keys(), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
