"""Isolate both Rite of the Hash'ey ranks on the MID2 ring control."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from rings_reference import loadout_args
from rage_reference import reference

RITES = ("halazzis_rite", "janalais_rite", "akilzons_rite", "nalorakks_rite")
PAIRS = ((0, 0), (8688, 0), (8689, 0), (8688, 8689), (8689, 8689))


def measure(i, trials=5000):
    a, b = PAIRS[i]
    args = []
    for s in loadout_args((2, 7967, 7967)):
        key = {"main_hand": a, "off_hand": b}.get(s.partition("=")[0])
        if key:
            s += f",enchant_id={key}"
        args.append(s)
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=17000000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        trials=trials,
    )
    if (
        "talents=" + d["talents"] not in args
        or "race=" + d["race"] not in args
        or any((d[buff] > 0) != bool(a or b) for buff in RITES)
    ):
        raise ValueError(i)
    return dict(
        main=a,
        off=b,
        **dict(zip(("crit", "haste", "mastery", "vers"), d["ratings"], strict=True)),
        **{
            k: d[k]
            for k in (
                "seconds",
                "seed",
                "dps",
                "se",
                "auto",
                "rampage",
                "rb",
                "dot",
                "swings",
                "rampages",
            )
        },
        **{b + s: d[b + s] for b in RITES for s in ("", "_starts", "_refreshes")},
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        out = None
        for row in pool.map(measure, range(len(PAIRS))):
            if out is None:
                out = csv.DictWriter(
                    sys.stdout, fieldnames=row.keys(), lineterminator="\n"
                )
                out.writeheader()
            out.writerow(row)
            sys.stdout.flush()
