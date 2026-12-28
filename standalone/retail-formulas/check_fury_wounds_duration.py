"""Duration sensitivity of frozen Deep Wounds predictions.

Audit the two reference samples offline by default. --run NEW_CSV launches
the eight long-duration M70 checks sequentially. The actors are paired by
profile, branch and talent. There is no cross-iteration pairing. A different
seed means a change in measured gain can also reflect sampling noise.
"""

import argparse
from math import fsum, hypot
from pathlib import Path

import check_fury_wounds_repeat as repeat
import check_fury_wounds_sources as sources
from check_rotation_report import require, rows, schema
import measure_fury_wounds as study
import verify_fury_rotation as base
import verify_fury_wounds as wounds

N, SECONDS, SEED = 150, 12000, 301903
BUDGET = dict(n=N, seconds=SECONDS, seed=SEED)


def check_counts(samples, n, seconds):
    """Fixed-duration totals are integer counts, with synchronized weapon swings."""
    hands = {}
    for key, sample in samples.items():
        for name, value in sample.items():
            if name.endswith("_per_s"):
                count = n * seconds * value
                require(
                    abs(count - round(count)) < 1e-6, f"{key} fractional {name} count"
                )
        # No haste procs or attack speed buffs in these controls. Same
        # weapons and initial phase on both lists with or without the bleed.
        for hand in base.HANDS:
            value = sample[f"simc_{hand}_per_s"]
            require(
                value == hands.setdefault(key[0], value), f"{key} mismatched swings"
            )


def compare(folder, path=None):
    """Reconcile both grids, then split direct errors on the two-bin grid."""
    require(
        N * SECONDS == repeat.N * repeat.SECONDS and SEED != repeat.SEED,
        "sample budget or seed",
    )
    phase = folder / "phase"
    grids, actors = repeat.inputs(folder, phase)
    short = repeat.audit(actors, folder / "repeat/execute.csv")
    long = repeat.audit(actors, path or folder / "duration/execute.csv", **BUDGET)
    check_counts(short, repeat.N, repeat.SECONDS)
    check_counts(long, N, SECONDS)
    # inputs() checked both grids. Recover the raw rates, including
    # the baseline casts omitted from the aggregate gain comparison.
    prior = phase / study.BASE
    columns = schema(False, False, wounds.SOURCES) | {"weapon_bins"}
    old = {
        (r["profile"], r["branch"]): r
        for r in rows(prior.read_bytes(), prior.name, columns)
    }
    new = wounds.predictions(phase / study.PREDICTION, 2)
    result = {}
    for samples, seconds in ((short, repeat.SECONDS), (long, SECONDS)):
        for pair, row in repeat.gains(grids, samples).items():
            parts = sources.breakdown(
                old[pair], new[pair], samples[*pair, 0], samples[*pair, 1]
            )
            totals = sources.summary(parts)
            require(
                abs(fsum(totals.values()) - row["errors"][1]) < 1e-6,
                f"{seconds} {pair} gain",
            )
            result[seconds, *pair] = dict(row, parts=parts, totals=totals)
    return grids, long, result


def show(grids, long, result):
    repeat.show(grids, long, n=N, seconds=SECONDS)
    print(
        "Изменение прироста SimC при переходе от 1200 к 12000 с, п.п. Далее стандартная ошибка при нулевой ковариации и верхняя оценка при произвольной корреляции."
    )
    for pair in base.CASES:
        short, extended = (result[s, *pair] for s in (repeat.SECONDS, SECONDS))
        diff = extended["gain"] - short["gain"]
        zero = hypot(short["se_zero_cov"], extended["se_zero_cov"])
        bound = short["se_bound"] + extended["se_bound"]
        print("/".join(pair), f"{diff:+.6f}  {zero:.6f}  {bound:.6f}")
    print(
        "Два интервала оружия. Вклад в ошибку прироста в п.п. по частоте прямых атак, урону за применение, автоатакам, кровотечению и нормировке. Последнее число — итог."
    )
    print(
        "Для Execute и Rampage указаны ошибки частоты без таланта и с ним в минуту, затем вклады частоты, урона и нормировки в п.п. и их сумма."
    )
    for (seconds, profile, branch), row in result.items():
        print(
            seconds,
            profile,
            branch,
            *(f"{v:+.6f}" for v in row["totals"].values()),
            f"{row['errors'][1]:+.6f}",
        )
        for action in ("execute", "rampage"):
            print(
                f"  {action:8}", *(f"{v:+.6f}" for v in row["parts"][action].values())
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=repeat.FOLDER)
    parser.add_argument("--simc", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, metavar="NEW_CSV")
    mode.add_argument("--check", type=Path, metavar="CSV")
    args = parser.parse_args()
    if args.simc and not args.run:
        parser.error("--simc requires --run")
    if args.run:
        _, actors = repeat.inputs(args.folder, args.folder / "phase")
        repeat.run(actors, args.run, (args.simc or base.SIMC).resolve(), **BUDGET)
    show(*compare(args.folder, args.run or args.check))


if __name__ == "__main__":
    main()
