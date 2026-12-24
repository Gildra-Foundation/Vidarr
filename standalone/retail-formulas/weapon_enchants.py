"""Control both weapon enchant ranks and duplicate callbacks on MID1."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from rings_reference import loadout_args
from rage_reference import reference

PAIRS = (
    (0, 0),
    (8041, 0),
    (0, 7983),
    (8041, 7983),
    (7983, 8041),
    (8041, 8041),
    (7983, 7983),
    (8040, 7982),
    (8041, 8040),
    (7982, 7983),
)


def measure(i):
    pair = PAIRS[i]
    args = loadout_args((1, 7967, 7967))
    for j, key in enumerate(("main_hand=", "off_hand=")):
        if pair[j]:
            k = next(n for n, v in enumerate(args) if v.startswith(key))
            args[k] += f",enchant_id={pair[j]}"
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=8900000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=True,
        lining=True,
        trials=5000,
    )
    if (
        "talents=" + d["talents"] not in args
        or d["race"] != "pandaren"
        or (d["genius_insight"] > 0) != bool(set(pair) & {8040, 8041})
        or (d["frenzied_focus"] > 0) != bool(set(pair) & {7982, 7983})
    ):
        raise ValueError(pair)
    return dict(
        main=pair[0],
        off=pair[1],
        **dict(zip(("crit", "haste", "mastery", "vers"), d["ratings"], strict=True)),
        **{
            k: d[k]
            for k in (
                "seconds",
                "seed",
                "dps",
                "se",
                "genius_insight",
                "genius_insight_starts",
                "genius_insight_refreshes",
                "frenzied_focus",
                "frenzied_focus_starts",
                "frenzied_focus_refreshes",
                "swings",
                "rampages",
                "auto",
                "rampage",
                "rb",
                "dot",
                "voidclaw",
            )
        },
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        writer = None
        for row in pool.map(measure, range(len(PAIRS))):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
