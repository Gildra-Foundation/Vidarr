"""Audit the DPS change from adding Imminent Demise on matching controls.

Use the original total for each denominator, so signed component errors sum
to the error in the percentage change. This comparison never runs SimC.
"""

import argparse
from math import fsum, isclose
from pathlib import Path
from statistics import mean

from check_rotation_report import require
from measure_fury_slayer import actor, audit

SOURCES = {
    "auto": ("auto_attack_mh", "auto_attack_oh"),
    "bt": ("bloodthirst",),
    "rb": ("raging_blow",),
    "rampage": ("rampage",),
    "ww": ("whirlwind",),
    "execute": ("execute",),
    "slayer": ("slayers_strike",),
}


def changes(before, after):
    def delta(k, total):
        return 100 * (after[k] - before[k]) / before[total]

    model = delta("dps", "dps")
    external = delta("simc_dps", "simc_dps")
    parts = {
        source: delta(f"{source}_dps", "dps")
        - fsum(delta(f"simc_{name}_dps", "simc_dps") for name in names)
        for source, names in SOURCES.items()
    }
    error = model - external
    require(
        isclose(fsum(parts.values()), error, abs_tol=1e-6),
        "incomplete DPS contribution breakdown",
    )
    return model, external, error, parts


def compare(baseline, treatment):
    _, before = audit(baseline)
    _, after = audit(treatment, True)
    require(before.keys() == after.keys(), "missing Slayer pairs")
    results = {}
    for pair, row in before.items():
        health, profile = pair
        text = actor(profile, health, True)
        require(
            text.count("/117385:1") == 1
            and text.replace("/117385:1", "") == actor(profile, health, False),
            "mismatched Slayer controls",
        )
        results[pair] = changes(row, after[pair])
    return results


def show(results):
    print(
        "Здоровье, профиль, изменение DPS в %, ошибка и вклад источников в процентных пунктах"
    )
    print("цель набор Rust SimC ошибка", *SOURCES)
    for (health, profile), (pred, ref, error, parts) in results.items():
        print(
            f"{health}% {profile}",
            *(f"{v:+.5f}" for v in (pred, ref, error, *parts.values())),
        )
    errors = [abs(v[2]) for v in results.values()]
    print(
        f"Средняя абсолютная ошибка {mean(errors):.5f} п.п., максимум {max(errors):.5f} п.п."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("treatment", type=Path)
    args = parser.parse_args()
    show(compare(args.baseline, args.treatment))
