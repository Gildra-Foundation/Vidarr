"""Measure Ula'tek usage and procs over several Recklessness windows."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from zuljan_reference import options, CASES, PROFILE
from rage_reference import reference

WINDOW = "voracious_heart_of_ulatek"
STACK = "devoured_strength"
RUNS = ((2, 60), (2, 90), (2, 110), (2, 150), (3, 150), (4, 150), (5, 150), (2, 210))


def measure(i, trials=5000):
    case, seconds = RUNS[i]
    args = options(CASES[case])
    args.append(
        next(s for s in PROFILE.read_text().splitlines() if s.startswith("trinket1="))
    )
    d = reference(
        (seconds, 0),
        extra=args,
        seed_offset=19000000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        trials=trials,
    )
    if (
        "talents=" + d["talents"] not in args
        or "race=" + d["race"] not in args
        or not d[WINDOW] > 0
    ):
        raise ValueError(i)
    return dict(
        reverse=CASES[case][2],
        enchant=CASES[case][3],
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
                "perfected_guillotine",
                "venomfang",
                "venomfang_burst",
                "devour_morsel",
                "devour_morsel_count",
                WINDOW,
                WINDOW + "_starts",
                STACK,
                STACK + "_stack",
            )
        }
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        out = None
        for row in pool.map(measure, range(len(RUNS))):
            if out is None:
                out = csv.DictWriter(
                    sys.stdout, fieldnames=row.keys(), lineterminator="\n"
                )
                out.writeheader()
            out.writerow(row)
            sys.stdout.flush()
