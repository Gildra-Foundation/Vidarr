"""Measure raid deltas at fixed gear, and gear deltas at fixed raid settings."""

import argparse
import csv
from pathlib import Path
from statistics import mean

from .fury_lust_reference import N, SEED, cases
from .fury_rank import retained, score, SQUISH_ANSWERS
from .fury_report import write
from .fury_slot_combat import build, profile
from .market_effects import digest

SINGLES = (
    "battle_shout",
    "mark_of_the_wild",
    "mystic_touch",
    "hunters_mark",
    "chaos_brand",
)


def inputs(root, *, venom=False):
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unexpected market allocations")
    encode = build(root / "m60/coated.txt", answers)
    for c in cases(root):
        changes = [(c["slot"], c["key"])] if c["slot"] else []
        line = retained(encode(changes), changes, venom=venom)
        if int(line.split()[1]) != c["haste"]:
            raise ValueError("incorrect haste")
        yield c, line


def controls(path, gear):
    ref = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            key = r["case"], r["mode"]
            expected = gear[key[0]]
            if (
                key in ref
                or any(r[k] != str(v) for k, v in expected.items() if k != "cmd")
                or (int(r["n"]), int(r["seed"])) != (N, SEED)
            ):
                raise ValueError("inconsistent native test")
            ref[key] = float(r["dps"])
    return ref


def compare(sample, ref, baseline="lust"):
    for (name, mode), dps in sample.items():
        native = ref[name, mode]
        error = 100 * (dps / native - 1)
        gain = 100 * (dps / sample["base", mode] - native / ref["base", mode])
        response = 100 * (dps / sample[name, baseline] - native / ref[name, baseline])
        yield dict(
            case=name,
            mode=mode,
            rust=round(dps, 4),
            simc=round(native, 4),
            dps_error_pct=round(error, 6),
            gain_error_pp=round(gain, 6),
            response_error_pp=round(response, 6),
        )


def run(root, exe, reference, output, workers):
    actor = root / "m73/actor.simc"
    actor.parent.mkdir(exist_ok=True)
    actor.write_text(profile())
    rows = list(inputs(root))
    ref = controls(reference, {c["case"]: c for c, _ in rows})
    sample = {}
    for mode in ("lust", *SINGLES, "combined"):
        group = rows[:1] if mode in SINGLES else rows
        values = score(
            exe,
            actor,
            [line for _, line in group],
            N,
            workers,
            bloodlust=True,
            raid=None if mode == "lust" else mode,
        )
        for (c, _), dps in zip(group, values, strict=True):
            sample[c["case"], mode] = dps
    report = list(compare(sample, ref))
    write(output, report)
    for mode in {r["mode"] for r in report}:
        swaps = [r for r in report if r["mode"] == mode and r["case"] != "base"]
        if swaps:
            print(mode, "gain_mae_pp", mean(abs(r["gain_error_pp"]) for r in swaps))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "reference", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=4)
    run(**vars(p.parse_args()))
