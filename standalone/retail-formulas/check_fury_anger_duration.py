"""SimC duration sensitivity for frozen Slayer Anger Management predictions.

Default is a read-only audit of the published CSV. Use --run NEW_CSV to
measure matched pairs in one process at a time. Nothing calls the model.
The two samples have equal total measured seconds per control and different
encounter boundaries. Their means are not paired by individual fight.
"""

import argparse
from contextlib import contextmanager
import csv
from hashlib import sha256
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

from check_rotation_report import DEFAULT, number, require, rows
import measure_fury_abandon as abandon
import measure_fury_anger as anger
import measure_fury_berserker as berserker
import measure_fury_cooldowns as study
import verify_fury_cooldowns as cd
import verify_fury_rotation as base

N, SECONDS = 50, 7560
SERIES = (abandon.SERIES, berserker.SERIES, anger.SERIES)
METRICS = sorted(set.union(*(set(series.observed_fields()) for series in SERIES)))
COLUMNS = [
    "health_pct",
    "profile",
    "berserker_rank",
    "anger",
    "n",
    "seconds",
    "seed",
    "prediction_sha256",
    "actor_sha256",
    "elapsed_s",
    *METRICS,
]


@contextmanager
def long_sample():
    # The existing controls all take their budget from this module.
    # Scope the longer horizon to the serial external checks only.
    old = cd.ITERATIONS, cd.SECONDS
    require(old[0] * old[1] == N * SECONDS, "different sample budget")
    cd.ITERATIONS, cd.SECONDS = N, SECONDS
    try:
        yield
    finally:
        cd.ITERATIONS, cd.SECONDS = old


def inputs(folder):
    frozen = {}
    paths = (DEFAULT / "abandon", DEFAULT / "berserker", folder)
    for series, path in zip(SERIES, paths, strict=True):
        records, cases = study.audit(path, series=series)
        digests = {r["file"]: r["sha256"] for r in records}
        for key, row in cases.items():
            health, profile, branch, *flags = key
            if branch != "slayer":
                continue
            control = series.adapter.Control(health, *flags)
            text = series.adapter.actor(profile, branch, control)
            rank = getattr(control, "berserker_rank", 0)
            active = int(series is anger.SERIES)
            label = health, profile, rank, active
            digest = digests[series.files[health]]
            require(label not in frozen, "duplicate frozen control")
            frozen[label] = (series, control, text, digest, row)
    require(len(frozen) == 40, "expected twenty pairs")
    for (h, p, r, a), (_, _, text, _, _) in frozen.items():
        if a:
            before = frozen[h, p, r, 0][2]
            require(
                text.count("/134032:1") == 1
                and text.replace("/134032:1", "") == before,
                "unmatched actor",
            )
    return frozen


def run(frozen, path, simc):
    base.verify_binary(simc)
    with path.open("x", newline="") as out, long_sample():
        writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        for i, key in enumerate(sorted(frozen), 1):
            h, p, r, a = key
            series, control, text, digest, _ = frozen[key]
            start = perf_counter()
            report = base.native(simc, text, N, SECONDS)
            elapsed = perf_counter() - start
            data = series.adapter.reference(report, p, "slayer", control)
            require(
                data.keys() == series.observed_fields(), f"{key} unexpected metrics"
            )
            series.check(data, "slayer", control, str(key), True)
            writer.writerow(
                dict(
                    health_pct=h,
                    profile=p,
                    berserker_rank=r,
                    anger=a,
                    n=N,
                    seconds=SECONDS,
                    seed=base.SEED,
                    prediction_sha256=digest,
                    actor_sha256=sha256(text.encode()).hexdigest(),
                    elapsed_s=f"{elapsed:.6f}",
                    **data,
                )
            )
            out.flush()
            print(
                f"{i}/{len(frozen)} {key} {elapsed:.3f}s", file=sys.stderr, flush=True
            )


def audit(frozen, path):
    """Check all forty ledgers, including actor signatures and sample settings."""
    observed = {}
    with long_sample():
        for row in rows(path.read_bytes(), path.name, set(COLUMNS)):
            key = (
                int(row["health_pct"]),
                row["profile"],
                int(row["berserker_rank"]),
                int(row["anger"]),
            )
            require(key in frozen and key not in observed, f"invalid case {key}")
            series, control, text, digest, _ = frozen[key]
            base.check(
                row,
                n=str(N),
                seconds=str(SECONDS),
                seed=str(base.SEED),
                prediction_sha256=digest,
                actor_sha256=sha256(text.encode()).hexdigest(),
            )
            fields = series.observed_fields()
            require(
                all(row[k] == "" for k in METRICS if k not in fields),
                f"{key} extra fields",
            )
            values = {k: number(row[k], k) for k in fields}
            series.check(values, "slayer", control, str(key), True)
            elapsed = number(row["elapsed_s"], "elapsed time")
            require(elapsed > 0, "invalid elapsed time")
            observed[key] = dict(values, elapsed_s=elapsed)
    require(frozen.keys() == observed.keys(), "incomplete duration study")
    return observed


def errors(frozen, observed):
    """Signed errors against the same frozen forecasts, using matched baselines."""
    result = {}
    for key, ref in observed.items():
        h, p, r, a = key
        if not a:
            continue
        old = h, p, r, 0
        row = frozen[key][-1]
        baseline = frozen[old][-1]
        gain = 100 * (row["dps"] / baseline["dps"] - 1)
        external = 100 * (ref["simc_dps"] / observed[old]["simc_dps"] - 1)
        result[h, p, r] = dict(
            dps_pct=100 * (row["dps"] / ref["simc_dps"] - 1),
            gain_pp=gain - external,
            reck_per_min=60
            * (row["recklessness_per_s"] - ref["simc_recklessness_per_s"]),
            uptime_pp=100
            * (row["recklessness_uptime"] - ref["simc_recklessness_uptime"]),
        )
    return result


def show(frozen, observed):
    print(
        f"SimC, {len(observed)} запусков по {N} × {SECONDS} с. Суммарное время {sum(v['elapsed_s'] for v in observed.values()):.3f} с."
    )
    short = {key: values[-1] for key, values in frozen.items()}
    for seconds, sample in ((cd.SECONDS, short), (SECONDS, observed)):
        differences = errors(frozen, sample)
        print(
            f"{seconds} с, {len(differences)} пар. Средняя абсолютная ошибка и максимум."
        )
        for field, unit in (
            ("dps_pct", "DPS, %"),
            ("gain_pp", "Прирост, п.п."),
            ("reck_per_min", "Recklessness в минуту"),
            ("uptime_pp", "Время Recklessness, п.п."),
        ):
            values = [abs(row[field]) for row in differences.values()]
            print(f"{unit}  {mean(values):.6f}  {max(values):.6f}")
        ses = [row["simc_se"] for row in sample.values()]
        print(
            f"Стандартная ошибка DPS по 40 контролям от {min(ses):.3f} до {max(ses):.3f}."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--folder",
        type=Path,
        default=DEFAULT / "anger",
        help="frozen Anger Management study",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", type=Path, metavar="CSV", help="audit another existing CSV"
    )
    mode.add_argument(
        "--run", type=Path, metavar="NEW_CSV", help="run 40 independent long controls"
    )
    parser.add_argument("--simc", type=Path)
    args = parser.parse_args()
    if args.simc and not args.run:
        parser.error("--simc requires --run")
    frozen = inputs(args.folder)
    if args.run:
        run(frozen, args.run, (args.simc or base.SIMC).resolve())
    path = args.run or args.check or args.folder / "duration/duration.csv"
    show(frozen, audit(frozen, path))


if __name__ == "__main__":
    main()
