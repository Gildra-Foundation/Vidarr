"""Audit the DPS change from adding Imminent Demise on matching controls.

Use the original total for each denominator, so signed component errors sum
to the error in the percentage change. Only --collect runs SimC, using previously frozen predictions.
"""

import argparse
from math import fsum, isclose
from pathlib import Path
from statistics import mean

from check_rotation_report import require
from measure_fury_slayer import (
    actor,
    audit,
    audit_reference,
    compare as reference,
    write,
)
from verify_fury_rotation import SIMC
from hashlib import sha256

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


LONG = 1800


def extended(folder, bundles, collect=False, simc=SIMC):
    # Both original bundles are audited by compare() before any launch.
    if collect:
        folder.mkdir(parents=True, exist_ok=False)
    cases = []
    digests = []
    for demise, source in zip((False, True), bundles, strict=True):
        dest = folder / ("demise.csv" if demise else "baseline.csv")
        if collect:
            controls = list(reference(source, simc.resolve(), demise, iterations=LONG))
            with dest.open("x", newline="") as stream:
                write(stream, controls)
        cases.append(audit_reference(source, demise, dest, LONG))
        digests.append(f"{sha256(dest.read_bytes()).hexdigest()}  {dest.name}\n")
    checksum = folder / "SHA256SUMS"
    if collect:
        with checksum.open("x") as stream:
            stream.writelines(digests)
    require(checksum.read_text() == "".join(digests), "extended sample checksum")
    return cases


def compare(baseline, treatment, *, folder=None, collect=False, simc=SIMC):
    _, before = audit(baseline)
    _, after = audit(treatment, True)
    if folder is not None:
        before, after = extended(folder, [baseline, treatment], collect, simc)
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
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--collect",
        type=Path,
        metavar="NEW_FOLDER",
        help="run 1800 iterations in the external control only",
    )
    modes.add_argument(
        "--check",
        type=Path,
        metavar="FOLDER",
        help="audit a saved 1800-iteration control",
    )
    parser.add_argument("--simc", type=Path)
    args = parser.parse_args()
    if args.simc and not args.collect:
        parser.error("--simc requires --collect")
    show(
        compare(
            args.baseline,
            args.treatment,
            folder=args.collect or args.check,
            collect=bool(args.collect),
            simc=args.simc or SIMC,
        )
    )
