"""Hold the plate stats fixed while toggling the two MID1 set thresholds."""

from concurrent.futures import ThreadPoolExecutor
import csv
from pathlib import Path
import sys
from prepare_weapons import WEAPONS
from rage_reference import reference

PLATE = "head shoulders chest wrists hands waist legs feet".split()


def options(pieces, main, full):
    profile = Path("../fury-poc/inputs/MID1.simc").read_text().splitlines()
    args = [
        s
        for s in profile
        if s.split("=")[0] in PLATE + ["race", "talents"]
        and not s.startswith(("wrists=", "hands="))
    ]
    # Keep the offensive stats but strip the embellishment and glove proc.
    args += [
        "wrists=plain,type=plate,stats=67str_52haste_61mastery_159armor",
        "hands=plain,type=plate,stats=93str_67haste_56vers_183armor",
        "main_hand=" + WEAPONS[main],
        "off_hand=" + WEAPONS[1 - main],
    ]
    if full:
        args.extend(s for s in profile if s.startswith(("back=", "neck=")))
    if pieces < 4:
        args.append(
            "set_bonus=" + "/".join(f"mid1_{p}pc=0" for p in (2, 4) if p > pieces)
        )
    return args


def measure(case):
    pieces, main, full = case
    args = options(*case)
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=6600000 + pieces * 1000 + main * 100 + full,
        native=True,
        unhinged=True,
        export_talents=True,
        euphoria=True,
        equipped=True,
        trials=5000,
    )
    if "talents=" + d["talents"] not in args or d["race"] != "pandaren":
        raise ValueError("Unexpected import")
    return dict(
        pieces=pieces,
        main=main,
        extra=full,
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
                "rampage",
                "odyn_casts",
                "odyn_ticks",
                "odyn_mh",
                "odyn_oh",
                "odyn_dot",
                "berserk",
            )
        },
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        for i, row in enumerate(
            pool.map(
                measure, [(p, h, f) for p in (0, 2, 4) for f in (0, 1) for h in (0, 1)]
            )
        ):
            if not i:
                writer = csv.DictWriter(
                    sys.stdout, fieldnames=row.keys(), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
