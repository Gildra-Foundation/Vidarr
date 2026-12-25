"""Audit conditional modifiers independently of M63's fixed-stat channels."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
from .market_set_projection import receipts
from .market_set_actions import RULES


def expected(gained):
    generic = 1.04 if 70847 in gained else 1.0
    shock = 1.10 if 58000 in gained else 1.0
    return (
        130 if 21975 in gained else 100,
        1.05 if 46832 in gained else 1.0,
        generic,
        generic * shock,
        shock,
        75 if 143395 in gained else 90,
    )


def report(source, static, actions, output):
    groups = defaultdict(Counter)
    with static.open() as first, actions.open() as second:
        for row, raw, line in zip(receipts(source), first, second, strict=True):
            unknown = int(raw.split()[2])
            conditional, missing, *stats = line.split()
            spells = set(row["gained"])
            matched = spells & RULES.keys()
            if (
                int(conditional) != len(matched)
                or int(missing) != unknown - len(matched)
                or tuple(map(float, stats)) != expected(spells)
            ):
                raise ValueError("unexpected action modifiers")
            spec = row["name"].split(".")[1]
            groups[spec].update(
                receipts=1,
                previous_unknown=int(unknown > 0),
                conditional=int(bool(matched)),
                still_unknown=int(int(missing) > 0),
                metadata_only=int(bool(row.get("metadataOnly"))),
                **{str(k): 1 for k in matched}
            )
    total = sum(groups.values(), Counter())
    if (
        len(groups) != 40
        or total["receipts"] != 58944
        or total["previous_unknown"] != 3821
    ):
        raise ValueError("unexpected M62 population")
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        cols = [
            "receipts",
            "metadata_only",
            "previous_unknown",
            "conditional",
            "still_unknown",
            *map(str, RULES),
        ]
        writer.writerow(["spec", *cols])
        for spec, c in sorted(groups.items()):
            writer.writerow([spec, *(c[k] for k in cols)])
    print(total)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("source", "static", "actions", "output"):
        p.add_argument(arg, type=Path)
    report(**vars(p.parse_args()))
