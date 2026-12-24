"""Isolate the MID1 glove effect at two levels of secondary stats."""

import csv
from pathlib import Path
import sys
from plate_reference import options
from rage_reference import reference


def measure(main, extra):
    args = [s for s in options(4, main, extra) if not s.startswith("hands=")]
    args.append(
        next(
            s
            for s in Path("../fury-poc/inputs/MID1.simc").read_text().splitlines()
            if s.startswith("hands=")
        )
    )
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=7200000 + 100 * main + extra,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=True,
        trials=5000,
    )
    if "talents=" + d["talents"] not in args or d["race"] != "pandaren":
        raise ValueError("Unexpected import")
    return dict(
        main=main,
        extra=extra,
        **dict(zip(("crit", "haste", "mastery", "vers"), d["ratings"], strict=True)),
        **{k: d[k] for k in ("seconds", "seed", "dps", "se", "voidclaw", "glove_procs")}
    )


if __name__ == "__main__":
    writer = None
    for extra in (0, 1):
        for main in (0, 1):
            row = measure(main, extra)
            if writer is None:
                writer = csv.DictWriter(sys.stdout, row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
