"""Real MID1 wrists with and without Voidclaw, paired with existing controls."""

import csv
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import sys
from plate_reference import options
from rage_reference import reference


def measure(row):
    main, extra, glove = row
    slots = ("wrists=", "hands=") if glove else ("wrists=",)
    args = [s for s in options(4, main, extra) if not s.startswith(slots)]
    args.extend(
        s
        for s in Path("../fury-poc/inputs/MID1.simc").read_text().splitlines()
        if s.startswith(slots)
    )
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=7500000 + 100 * main + 10 * extra + glove,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=bool(glove),
        lining=True,
        trials=5000,
    )
    if "talents=" + d["talents"] not in args or d["race"] != "pandaren":
        raise ValueError("Unexpected import")
    return dict(
        main=main,
        extra=extra,
        glove=glove,
        **dict(zip(("crit", "haste", "mastery", "vers"), d["ratings"], strict=True)),
        **{
            k: d[k]
            for k in (
                "seconds",
                "seed",
                "dps",
                "se",
                "insight",
                "starts",
                "refreshes",
                "auto",
                "rampage",
            )
        },
        voidclaw=d.get("voidclaw", 0)
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        writer = None
        for row in pool.map(measure, product((0, 1), repeat=3)):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
