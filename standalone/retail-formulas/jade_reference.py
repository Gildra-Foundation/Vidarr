"""MID2 four-piece controls with the same Pandaren Slayer and weapon pair."""

import csv
from pathlib import Path
import sys
from plate_reference import PLATE, options
from rage_reference import reference


def loadout(pieces, main):
    args = [s for s in options(4, main, False) if s.partition("=")[0] not in PLATE]
    for line in Path("../fury-poc/inputs/MID2.simc").read_text().splitlines():
        slot = line.partition("=")[0]
        if slot not in PLATE:
            continue
        if slot == "wrists":
            line = (
                "wrists=plain,type=plate,stats=103str_16crit_56haste_63mastery_213armor"
            )
        elif slot == "legs":
            line = "legs=plain,type=plate,stats=248str_209crit_435armor"
        elif slot == "head":
            line = line.partition(",gem_id=")[0]
        args.append(line)
    if pieces < 4:
        args.append(
            "set_bonus=" + "/".join(f"mid2_{p}pc=0" for p in (2, 4) if p > pieces)
        )
    return args


def measure(pieces, main):
    args = loadout(pieces, main)
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=6800000 + pieces * 1000 + main * 100,
        native=True,
        unhinged=True,
        export_talents=True,
        euphoria=True,
        equipped=True,
        trials=5000,
    )
    if (
        "talents=" + d["talents"] not in args
        or d["race"] != "pandaren"
        or (d["tier_crit"] > 0) != (pieces == 4)
    ):
        raise ValueError("Unexpected import")
    d["blood"] = (
        d["bt"]
        + d["bloodthirst_bladestorm_unhinged"]
        + d["bloodbath_bladestorm_unhinged"]
    )
    return dict(
        pieces=pieces,
        main=main,
        **dict(zip(("crit", "haste", "mastery", "vers"), d["ratings"], strict=True)),
        **{
            k: d[k]
            for k in (
                "strength",
                "armor",
                "seconds",
                "seed",
                "dps",
                "se",
                "rage",
                "rampages",
                "reck",
                "tier_crit",
                "rb",
                "blood",
                "auto",
                "wild",
            )
        },
    )


if __name__ == "__main__":
    for pieces in (0, 2, 4):
        for main in (0, 1):
            row = measure(pieces, main)
            if not pieces and not main:
                writer = csv.DictWriter(
                    sys.stdout, fieldnames=row.keys(), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
