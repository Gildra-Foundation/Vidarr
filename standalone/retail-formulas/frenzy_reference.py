"""Measure asynchronous Frenzy and Frenzied Enrage in a native Slayer rotation."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from unhinged_reference import talents
from rage_reference import reference


def options(mask):
    suffix = "".join(
        "/" + name + ":1"
        for bit, name in enumerate(["frenzy", "frenzied_enrage"])
        if mask & (1 << bit)
    )
    tree = dict(
        spec_talents=suffix,
        hero_talents="/violent_euphoria:1",
        class_talents="/overwhelming_rage:1/frothing_berserker:1",
    )
    return [s + tree[s.split("=")[0]] for s in talents(7)]


def surge_options(mask):
    suffix = "".join(
        "/" + name + ":1"
        for bit, name in enumerate(
            ["fresh_meat", "focus_in_chaos", "surge_of_adrenaline"]
        )
        if mask & (1 << bit)
    )
    return [s + suffix if s.startswith("spec_talents=") else s for s in options(3)]


def measure(case, surge=False):
    mask, seconds, rating = case
    d = reference(
        (seconds, rating),
        extra=surge_options(mask) if surge else options(mask),
        seed_offset=(1280000 if surge else 1160000) + mask * 10000,
        native=True,
        demise=True,
        unhinged=True,
        euphoria=True,
        trials=5000,
    )
    return dict(
        mask=63,
        **{
            k: d[k]
            for k in (
                "seconds",
                "rating",
                "seed",
                "dps",
                "se",
                "rage",
                "rampages",
                "auto",
                "euphoria",
                "regular_bt",
                "regular_bb",
                "raging",
                "crushing",
                "frenzy",
                "enrage",
            )
        },
        **({"surge": d["surge"]} if surge else {}),
        nodes=mask
    )


if __name__ == "__main__":
    surge = sys.argv[2:] == ["--surge"]
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                lambda c: measure(c, surge),
                (
                    [(m, 150, r) for m in (1, 2, 4, 7) for r in (0, 550)]
                    if surge
                    else [
                        (m, s, r)
                        for m in (1, 2, 3)
                        for s in (95, 210)
                        for r in (0, 550)
                    ]
                ),
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
