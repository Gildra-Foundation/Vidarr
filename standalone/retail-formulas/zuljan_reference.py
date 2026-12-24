"""MID2 weapons, with or without the second piece of Bite of Zul'jan."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import csv
import sys
from rings_reference import loadout_args
from rage_reference import reference

PROFILE = Path("../fury-poc/inputs/MID2.simc")
# weapons, trinket, reverse, enchant on both
CASES = (
    (0, 1, 0, 8689),
    (1, 0, 0, 8689),
    (1, 1, 0, 8689),
    (1, 1, 1, 8689),
    (1, 1, 0, 0),
    (1, 1, 0, 8688),
)


def options(case):
    native, trinket, reverse, enchant = case
    lines = dict(s.split("=", 1) for s in PROFILE.read_text().splitlines() if "=" in s)
    args = loadout_args((2, 7967, 7967))
    slots = ("main_hand", "off_hand")
    controls = dict(s.split("=", 1) for s in args)
    hands = [
        (lines if native else controls)[slot].partition(",enchant_id=")[0]
        + (f",enchant_id={enchant}" if enchant else "")
        for slot in slots
    ]
    if reverse:
        hands.reverse()
    args = [s for s in args if s.partition("=")[0] not in slots]
    args.extend(k + "=" + w for k, w in zip(slots, hands, strict=True))
    if trinket:
        args.append("trinket2=" + lines["trinket2"])
    return args


def measure(i, trials=5000):
    case = CASES[i]
    args = options(case)
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=18000000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        trials=trials,
    )
    native, trinket, reverse, enchant = case
    keys = ("guillotine", "perfected_guillotine", "venomfang", "venomfang_burst")
    if (
        "talents=" + d["talents"] not in args
        or "race=" + d["race"] not in args
        or any(
            (d[k] > 0) != bool(v)
            for k, v in zip(
                keys,
                (trinket and not native, trinket and native, native, native),
                strict=True,
            )
        )
    ):
        raise ValueError(i)
    return dict(
        native=native,
        trinket=trinket,
        reverse=reverse,
        enchant=enchant,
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
                *keys,
            )
        },
        **{k + "_count": d[k + "_count"] for k in keys},
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        out = None
        for row in pool.map(measure, range(len(CASES))):
            if out is None:
                out = csv.DictWriter(
                    sys.stdout, fieldnames=row.keys(), lineterminator="\n"
                )
                out.writeheader()
            out.writerow(row)
            sys.stdout.flush()
