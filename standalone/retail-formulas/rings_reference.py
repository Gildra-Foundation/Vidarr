"""Both real ring pairs with fixed gem stats and four enchant combinations."""

from concurrent.futures import ThreadPoolExecutor
import csv
from itertools import product
from pathlib import Path
import sys
from jade_reference import loadout
from plate_reference import options
from rage_reference import reference


def loadout_args(row):
    season, first, second = row
    lines = Path(f"../fury-poc/inputs/MID{season}.simc").read_text().splitlines()
    if season == 1:
        args = [
            s for s in options(4, 0, True) if not s.startswith(("wrists=", "hands="))
        ]
        args.extend(s for s in lines if s.startswith(("wrists=", "hands=")))
    else:
        args = [s for s in loadout(4, 0) if not s.startswith(("race=", "talents="))]
        args.extend(s for s in lines if s.startswith(("race=", "talents=")))
    for slot, enchant in enumerate((first, second), 1):
        ring = next(s for s in lines if s.startswith(f"finger{slot}="))
        if not ring.endswith(",enchant_id=7967"):
            raise ValueError(ring)
        args.append(
            ring.removesuffix(",enchant_id=7967")
            + (f",enchant_id={enchant}" if enchant else "")
        )
    return args


def measure(row, trials=5000):
    season, first, second = row
    args = loadout_args(row)
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=8100000 + 100 * season + 10 * (first % 10) + second % 10,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=season == 1,
        lining=season == 1,
        trials=trials,
    )
    if "talents=" + d["talents"] not in args or "race=" + d["race"] not in args:
        raise ValueError("Race or talent drift")
    return dict(
        season=season,
        first=first,
        second=second,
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
                "execute_mh",
                "execute_oh",
                "wild",
                "tier_crit",
            )
        },
        voidclaw=d.get("voidclaw", 0),
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        writer = None
        cases = (
            (season, *pair)
            for season, pair in product(
                (1, 2), ((0, 0), (7967, 0), (7967, 7966), (7967, 7967))
            )
        )
        for row in pool.map(measure, cases):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
