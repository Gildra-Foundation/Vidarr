"""Inject the isolated M61 response into the matching M60 replay only."""

import argparse
import csv
import math
from pathlib import Path
from .market_owned import actors, profile
from .market_controls import BUFFS, SEED, ITERATIONS


def calibration(rows):
    controls = {}
    for r in rows:
        if r["spec"] != "augmentation-evoker" or r["trial"] not in (
            "base",
            "tie",
            "cross",
            "tie_disabled",
            "cross_disabled",
        ):
            continue
        if (
            r["trial"] in controls
            or int(r["seed"]) != SEED
            or int(r["iterations"]) != ITERATIONS
        ):
            raise ValueError("unexpected control")
        controls[r["trial"]] = r

    def ratings(key):
        return [float(controls[key][k]) for k in ("crit", "haste", "mastery", "vers")]

    for key, expected in [
        ("base", [25, 0]),
        ("tie", [25, 0]),
        ("cross", [0, 25]),
        ("tie_disabled", [0, 0]),
        ("cross_disabled", [0, 0]),
    ]:
        if [float(controls[key][k]) for k in BUFFS[:2]] != expected:
            raise ValueError("unexpected potion uptime")
    if (
        ratings("tie") != ratings("tie_disabled")
        or ratings("cross") != ratings("cross_disabled")
        or ratings("tie") != [246, 163, 246, 0]
        or ratings("cross") != [247, 163, 246, 0]
        or ratings("base") != [225, 163, 246, 0]
    ):
        raise ValueError("different rating breakpoint")

    def dps(k):
        x = float(controls[k]["dps"])
        if not math.isfinite(x) or x <= 0:
            raise ValueError("invalid combat sample")
        return x

    # Ratio of ratios removes the effect of one extra point without the potion.
    factor = (dps("cross") / dps("tie")) / (dps("cross_disabled") / dps("tie_disabled"))
    return (
        "potion "
        + " ".join(
            str(int(x)) for key in ("base", "tie", "cross") for x in ratings(key)
        )
        + " "
        + str(factor)
    )


def prepare(controls, source, output):
    with controls.open() as f:
        line = calibration(csv.DictReader(f))
    match = next(profile(a) for a in actors() if a["spec"] == "augmentation-evoker")
    count = 0
    with source.open() as f, output.open("w") as out:
        for record in f:
            out.write(record)
            if record.strip() == match:
                gear = next(f)
                if gear.split()[28:32] != ["225", "163", "81", "0"]:
                    raise ValueError("different equipped ratings")
                out.write(gear)
                print(line, file=out)
                count += 1
    if not count:
        raise ValueError("missing actor")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("controls", "source", "output"):
        p.add_argument(arg, type=Path)
    prepare(**vars(p.parse_args()))
