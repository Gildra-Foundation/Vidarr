"""Hold armor and weapons fixed and import only the MID1 race and talents."""

import csv
from pathlib import Path
import sys
from rage_reference import reference


def measure(rating):
    lines = Path("../fury-poc/inputs/MID1.simc").read_text().splitlines()
    (race,) = [s for s in lines if s.startswith("race=")]
    (tree,) = [s for s in lines if s.startswith("talents=")]
    if race != "race=pandaren":
        raise ValueError(race)
    row = reference(
        (150, rating),
        extra=[race, tree, "gear_armor=1001"],
        seed_offset=5401001,
        native=True,
        unhinged=True,
        export_talents=True,
        trials=5000,
    )
    if "talents=" + row["talents"] != tree or row["race"] != "pandaren":
        raise ValueError("Unexpected SimC profile")
    return {
        k: row[k]
        for k in (
            "race",
            "seconds",
            "rating",
            "seed",
            "dps",
            "se",
            "rage",
            "wild",
            "swings",
            "strength",
            "crit_rating",
            "haste_rating",
        )
    }


if __name__ == "__main__":
    for rating in (0, 550):
        row = measure(rating)
        if not rating:
            writer = csv.DictWriter(
                sys.stdout, fieldnames=row.keys(), lineterminator="\n"
            )
            writer.writeheader()
        writer.writerow(row)
        sys.stdout.flush()
