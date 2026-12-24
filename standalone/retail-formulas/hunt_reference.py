"""Use all 14 non-trinket slots, actual weapons, gems and enchantments from MID1."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import csv
from rage_reference import reference
from equipped_reference import SLOTS

PROFILE = Path("../fury-poc/inputs/MID1.simc")
CASES = (
    ("humanoid", 8041, 7983, 0),
    ("beast", 8041, 7983, 0),
    ("raid_random", 8041, 7983, 0),
    ("raid_random", 8041, 7983, 1),
    ("raid_random", 7983, 7983, 0),
    ("raid_random", 8041, 8041, 0),
)


def args_for(case):
    target, main, off, reverse = case
    lines = dict(s.split("=", 1) for s in PROFILE.read_text().splitlines() if "=" in s)
    args = [f"{k}={lines[k]}" for k in ("race", "talents", *SLOTS[:12])]
    weapons = [
        lines[k].partition(",enchant_id=")[0] + f",enchant_id={e}"
        for k, e in zip(SLOTS[-2:], (main, off), strict=True)
    ]
    if reverse:
        weapons.reverse()
    args.extend(f"{k}={w}" for k, w in zip(SLOTS[-2:], weapons, strict=True))
    args.append("midnight.darkmoon_hunt_race=" + target)
    return args


def measure(i, trials=5000):
    args = args_for(CASES[i])
    d = reference(
        (150, 0),
        extra=args,
        seed_offset=9200000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=True,
        lining=True,
        trials=trials,
    )
    target, main, off, reverse = CASES[i]
    if (
        "talents=" + d["talents"] not in args
        or d["race"] != "pandaren"
        or (d["masterful_hunt"] > 0) != (target != "beast")
        or (d["focused_hunt"] > 0) != (target != "humanoid")
    ):
        raise ValueError(i)
    return dict(
        case=i,
        main=main,
        off=off,
        reverse=reverse,
        **dict(zip(("crit", "haste", "mastery", "vers"), d["ratings"], strict=True)),
        **{
            k: d[k]
            for k in (
                "seconds",
                "seed",
                "dps",
                "se",
                "masterful_hunt",
                "focused_hunt",
                "genius_insight",
                "frenzied_focus",
                "swings",
                "rampages",
                "auto",
                "rampage",
                "rb",
                "dot",
                "voidclaw",
                "wild",
            )
        },
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        writer = None
        for row in pool.map(measure, range(len(CASES))):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
