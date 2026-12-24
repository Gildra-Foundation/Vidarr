"""Full native MID2 gear, with paired Omnium-off controls."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from zuljan_reference import options, CASES, PROFILE
from rage_reference import reference
from equipped_reference import SLOTS

RUNS = [(omnium, i, 150) for omnium in (0, 1) for i in (2, 3, 4, 5)] + [
    (1, 2, s) for s in (90, 210)
]


def gear(omnium, case):
    lines = dict(s.split("=", 1) for s in PROFILE.read_text().splitlines() if "=" in s)
    args = options(case)
    out = [s for s in args if s.partition("=")[0] in ("main_hand", "off_hand")]
    for key in ("race", "talents", *SLOTS[:-2]):
        out.append(key + "=" + lines[key])
    if omnium:
        out.append("omnium_talents=" + lines["omnium_talents"])
    return out


def measure(i, trials=5000):
    omnium, case, seconds = RUNS[i]
    args = gear(omnium, CASES[case])
    d = reference(
        (seconds, 0),
        extra=args,
        seed_offset=20000000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        lining=True,
        trials=trials,
    )
    if (
        "talents=" + d["talents"] not in args
        or "race=" + d["race"] not in args
        or bool(d["rune_of_unleashed_fire"]) != bool(omnium)
    ):
        raise ValueError(i)
    return dict(
        omnium=omnium,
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
                "rune_of_unleashed_fire",
                "rune_of_unleashed_fire_lingering",
                "venomcursed_critical_strike",
                "venomcursed_ascendance",
                "insight",
                "rune_of_masterful_cunning",
                "rune_of_unleashed_fire_count",
                "rune_of_unleashed_fire_lingering_count",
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
