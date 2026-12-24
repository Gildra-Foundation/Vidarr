"""Isolate each MID1 trinket, then verify both on the complete profile."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from hunt_reference import PROFILE, CASES, args_for
from rage_reference import reference

BUFFS = ("alnsight", "alnscorned_essence", "heart_of_ancient_hunger")


def measure(i, trials=5000):
    mask, case = ((1, 2), (2, 2), (3, 2), (3, 3), (3, 4), (3, 5))[i]
    args = args_for(CASES[case])
    for n in range(2):
        if mask & (1 << n):
            args.append(
                next(
                    s
                    for s in PROFILE.read_text().splitlines()
                    if s.startswith(f"trinket{n+1}=")
                )
            )
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=13000000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=True,
        lining=True,
        trials=trials,
    )
    if (
        "talents=" + d["talents"] not in args
        or d["race"] != "pandaren"
        or any(
            (d[b] > 0) != bool(mask & bit)
            for b, bit in zip(BUFFS, (1, 1, 2), strict=True)
        )
    ):
        raise ValueError(i)
    _, a, b, rev = CASES[case]
    return dict(
        mask=mask,
        main=a,
        off=b,
        reverse=rev,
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
                "voidclaw",
            )
        },
        **{
            b + s: d[b + s]
            for b in BUFFS
            for s in ("", "_starts", "_refreshes", "_stack")
        },
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        out = None
        for row in pool.map(measure, range(6)):
            if out is None:
                out = csv.DictWriter(
                    sys.stdout, fieldnames=row.keys(), lineterminator="\n"
                )
                out.writeheader()
            out.writerow(row)
            sys.stdout.flush()
