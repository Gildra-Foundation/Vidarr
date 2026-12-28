"""Recheck both frozen Deep Wounds grids against eight fresh M70 samples.

The default command only audits the archived CSV. --run NEW_CSV launches
one external process per actor, sequentially. Both sides use the same seed.
The reports do not give paired covariance, so first-order SEs include both
the zero-covariance estimate and a bound for unrestricted correlation.
"""

import argparse
import csv
from hashlib import sha256
from math import fsum, hypot
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

from check_rotation_report import DEFAULT, HERO_ONLY, cases, number, require, rows
import measure_fury_wounds as study
import verify_fury_rotation as base
import verify_fury_wounds as wounds

N, SECONDS, SEED = 1500, 1200, 301902
FOLDER = DEFAULT / "wounds"
SOURCES = {k for k in wounds.OBSERVED if "wounds" not in k}
COLUMNS = [
    "profile",
    "branch",
    "deep_wounds",
    "n",
    "seconds",
    "seed",
    "actor_sha256",
    "single_sha256",
    "double_sha256",
    "elapsed_s",
    *sorted(wounds.OBSERVED),
]


def inputs(folder, phase):
    single = study.audit(folder)[1]
    double = study.audit(phase, 2, folder)[1]
    actors = {}
    for enabled in (0, 1):
        name = study.PREDICTION if enabled else study.BASE
        primary = folder if enabled else study.EXECUTE
        hashes = [sha256((d / name).read_bytes()).hexdigest() for d in (primary, phase)]
        for pair in base.CASES:
            text = wounds.actor(*pair) if enabled else base.actor(*pair, execute=True)
            actors[*pair, enabled] = (text, *hashes)
    return (single, double), actors


def run(actors, path, simc, *, n=N, seconds=SECONDS, seed=SEED):
    base.verify_binary(simc)
    # The common settings() and report verifier read the same seed. Restore
    # their original value before checking the primary study again.
    original = base.SEED
    try:
        base.SEED = seed
        with path.open("x", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            for i, (key, (text, one, two)) in enumerate(sorted(actors.items()), 1):
                p, b, on = key
                start = perf_counter()
                report = base.native(simc, text, n, seconds)
                elapsed = perf_counter() - start
                values = (
                    wounds.reference(report, p, b, n, seconds)
                    if on
                    else base.reference(report, p, b, n, seconds, execute=True)
                )
                require(
                    values.keys() == (wounds.OBSERVED if on else SOURCES),
                    "unexpected metrics",
                )
                writer.writerow(
                    dict(
                        profile=p,
                        branch=b,
                        deep_wounds=on,
                        n=n,
                        seconds=seconds,
                        seed=seed,
                        actor_sha256=sha256(text.encode()).hexdigest(),
                        single_sha256=one,
                        double_sha256=two,
                        elapsed_s=f"{elapsed:.6f}",
                        **values,
                    )
                )
                stream.flush()
                print(
                    f"{i}/{len(actors)} {key} {elapsed:.3f}s",
                    file=sys.stderr,
                    flush=True,
                )
    finally:
        base.SEED = original


def audit(actors, path, *, n=N, seconds=SECONDS, seed=SEED):
    samples = {}
    for row in rows(path.read_bytes(), path.name, set(COLUMNS)):
        pair = row["profile"], row["branch"]
        on = int(row["deep_wounds"])
        key = (*pair, on)
        require(key in actors and key not in samples, f"invalid case {key}")
        text, one, two = actors[key]
        base.check(
            row,
            deep_wounds=str(on),
            n=str(n),
            seconds=str(seconds),
            seed=str(seed),
            actor_sha256=sha256(text.encode()).hexdigest(),
            single_sha256=one,
            double_sha256=two,
        )
        if on:
            sample = wounds.observed(row, pair)
        else:
            require(
                all(row[k] == "" for k in wounds.OBSERVED - SOURCES),
                f"{key} extra wound fields",
            )
            sample = {k: number(row[k], k) for k in SOURCES}
            damage = fsum(
                v for k, v in sample.items() if k.endswith("_dps") and k != "simc_dps"
            )
            require(
                all(v >= 0 for v in sample.values())
                and sample["simc_enrage_fraction"] <= 1
                and abs(damage - sample["simc_dps"]) <= 1e-7,
                f"{key} baseline damage",
            )
            for action in (*base.HANDS, *base.ATTACKS, "execute"):
                active = action != "whirlwind" or pair[1] == "slayer"
                require(
                    all(
                        (sample[f"simc_{action}_{field}"] > 0) == active
                        for field in ("dps", "per_s")
                    ),
                    f"{key} {action} activity",
                )
        elapsed = number(row["elapsed_s"], "time")
        require(elapsed > 0 and sample["simc_se"] > 0, f"{key} time or uncertainty")
        samples[key] = dict(sample, elapsed_s=elapsed)
    require(samples.keys() == actors.keys(), "incomplete repeat study")
    return samples


def gains(grids, samples):
    comparisons = {}
    for pair in base.CASES:
        off, on = (samples[*pair, k] for k in (0, 1))
        x, y = off["simc_dps"], on["simc_dps"]
        ratio = y / x
        gain = 100 * (ratio - 1)
        # Standard errors of the two first-order terms of 100 * (y/x - 1).
        a, b = 100 * on["simc_se"] / x, 100 * ratio * off["simc_se"] / x
        comparisons[pair] = dict(
            gain=gain,
            se_zero_cov=hypot(a, b),
            se_bound=a + b,
            errors=[grid[pair]["gain_pct"] - gain for grid in grids],
            dps_errors=[100 * (grid[pair]["dps"] / y - 1) for grid in grids],
        )
    return comparisons


def show(grids, samples, *, n=N, seconds=SECONDS):
    results = gains(grids, samples)
    elapsed = fsum(row["elapsed_s"] for row in samples.values())
    print(
        f"SimC, {len(samples)} запусков по {n} × {seconds} с, суммарно {elapsed:.3f} с."
    )
    print(
        "Прирост SimC в %, SE при нулевой ковариации, граница SE, ошибки прироста для одного и двух интервалов в п.п."
    )
    for pair, r in results.items():
        print(
            f"{'/'.join(pair):12} {r['gain']:+.6f}  {r['se_zero_cov']:.6f}  {r['se_bound']:.6f}  "
            f"{r['errors'][0]:+.6f}  {r['errors'][1]:+.6f}"
        )
    # For any realization, the change in MAE is at most the mean absolute
    # change of the four gains. The triangle inequality in L2 gives this
    # first-order RMS bound, without assuming independent pairs or signs.
    rms = mean(r["se_bound"] for r in results.values())
    print(
        f"Верхняя оценка СКО ошибки измерения MAE прироста для каждой сетки в первом приближении  {rms:.6f} п.п."
    )
    for i in range(len(grids)):
        for field, title in (("errors", "прироста, п.п."), ("dps_errors", "DPS, %")):
            values = [abs(row[field][i]) for row in results.values()]
            print(
                f"Интервалов {i+1}, средний модуль и максимум ошибки {title}  {mean(values):.6f}  {max(values):.6f}"
            )


def decompose(phase, samples):
    # Normalize each change by its own model's total without the talent.
    prior = cases(study.BASE, (phase / study.BASE).read_bytes(), 2)
    after = wounds.predictions(phase / study.PREDICTION, 2)
    sources = {k: v for k, v in wounds.SOURCES.items() if k not in HERO_ONLY}
    sources["wounds"] = ("deep_wounds",)
    result = {}
    for pair in base.CASES:
        old, new = prior[pair], after[pair]
        off, on = (samples[*pair, i] for i in (0, 1))
        parts = {}
        for name, actions in sources.items():
            delta = float(new[f"{name}_dps"]) - old["parts"].get(name, 0)
            ref = fsum(
                on[f"simc_{k}_dps"] - off.get(f"simc_{k}_dps", 0) for k in actions
            )
            parts[name] = 100 * (delta / old["dps"] - ref / off["simc_dps"])
        total = 100 * (
            float(new["dps"]) / old["dps"] - on["simc_dps"] / off["simc_dps"]
        )
        require(abs(fsum(parts.values()) - total) < 1e-6, f"{pair} gain by source")
        result[pair] = parts
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--phase", type=Path)
    parser.add_argument("--simc", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, metavar="NEW_CSV")
    mode.add_argument("--check", type=Path, metavar="CSV")
    args = parser.parse_args()
    if args.simc and not args.run:
        parser.error("--simc requires --run")
    grids, actors = inputs(args.folder, args.phase or args.folder / "phase")
    if args.run:
        run(actors, args.run, (args.simc or base.SIMC).resolve())
    path = args.run or args.check or args.folder / "repeat/execute.csv"
    samples = audit(actors, path)
    show(grids, samples)
    parts = decompose(args.phase or args.folder / "phase", samples)
    print(
        "Вклад в ошибку прироста при двух интервалах, п.п.", *next(iter(parts.values()))
    )
    for pair, row in parts.items():
        print("/".join(pair), *(f"{v:+.5f}" for v in row.values()))


if __name__ == "__main__":
    main()
