"""Compare shared Fury predictions against an independently frozen full study.

Use BINARY NEW_FOLDER --series NAME --full CONTROL or
--check FOLDER --series NAME --full CONTROL. Only the first mode runs the
requested binary, once per target phase. Neither mode runs SimC.
"""

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import subprocess
import sys

from check_rotation_report import require
from compare_fury_snap import UNIT
import measure_fury_burst_passives as burst
import measure_fury_cooldowns as study
import measure_fury_passives as passives
import measure_fury_snap as snap

SERIES = {s.name: s for s in (passives.SERIES, snap.SERIES, burst.SERIES)}


def run(binary, folder, series):
    """Freeze both shared measurements without access to the full-study path."""
    if not sys.platform.startswith("linux"):
        raise RuntimeError("RSS units require Linux")
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for health, filename in series.files.items():
        phase = ["--execute"] if health == 15 else []
        command = [binary, "5", f"--{series.name}", "--shared", *phase]
        records.append(study.measure(command, folder / filename))
    with (folder / study.MANIFEST).open("x", newline="") as stream:
        study.write(stream, records)


@dataclass(frozen=True)
class Cost:
    seconds: Decimal
    rss: int

    @classmethod
    def forecasts(cls, records, series):
        forecasts = [r for r in records if r["file"] in series.files.values()]
        return cls(
            sum(Decimal(r["seconds"]) for r in forecasts),
            max(int(r["max_rss_kib"]) for r in forecasts),
        )


@dataclass(frozen=True)
class Comparison:
    full: Cost
    shared: Cost
    cases: int
    fields: int
    changes: list
    max_states: int
    max_links: int
    max_residual: Decimal


def audit(folder, full, series):
    """Validate both processes and pair every output by its actual build."""
    require(folder.resolve() != full.resolve(), "use an independent full study")
    first, second = series.files.values()
    # The common manifest validator checks an ordered prefix and a last
    # process. For shared runs the latter is the 15% forecast itself.
    records = study.manifest(folder, [folder / first], second)
    shared = study.predictions(folder, series)
    # Validate the external report and its frozen actor hashes offline.
    # Compare only the two Rust forecasts, using their original decimals.
    controls, _ = study.audit(full, series)
    baseline = study.predictions(full, series)
    require(shared.keys() == baseline.keys(), "different prediction cases")
    changes = []
    checked = 0
    for key, row in shared.items():
        prior = baseline[key]
        for field in sorted(series.prediction_fields(key[0])):
            a, b = prior[field], row[field]
            checked += 1
            if field in ("profile", "branch", "grid"):
                require(a == b, f"{key} {field}")
                continue
            before, after = Decimal(a), Decimal(b)
            if field == "residual":
                require(
                    0 <= before <= Decimal("1e-10") and 0 <= after <= Decimal("1e-10"),
                    f"{key} residual",
                )
            # Only damage may differ through rounding. Flow, resources,
            # graph, residual, rates, flags and uptimes must all match.
            if before != after:
                delta = after - before
                require(
                    (field == "dps" or field.endswith("_dps"))
                    and field in UNIT
                    and abs(delta) <= UNIT[field],
                    f"{key} {field} changed by {delta}",
                )
                changes.append((key, field, delta))
    return Comparison(
        Cost.forecasts(controls, series),
        Cost.forecasts(records, series),
        len(shared),
        checked,
        changes,
        max(int(r["states"]) for r in shared.values()),
        max(int(r["links"]) for r in shared.values()),
        max(Decimal(r["residual"]) for r in shared.values()),
    )


def show(result):
    print(
        f"Проверено {result.cases} прогнозов и {result.fields} полей. "
        f"Различий в пределах округления {len(result.changes)}."
    )
    for key, field, delta in result.changes:
        print(f"{key}  {field}  {delta:+}")
    print(
        f"Максимумы на прогноз  {result.max_states} состояний  "
        f"{result.max_links} связей  невязка {result.max_residual}"
    )
    for label, cost in (("Полный", result.full), ("Общий", result.shared)):
        print(f"{label} расчёт  {cost.seconds} с  пик RSS {cost.rss} КиБ")
    print(
        f"Ускорение {result.full.seconds / result.shared.seconds:.4f}×  "
        f"изменение пика RSS {result.shared.rss / result.full.rss - 1:+.3%}"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--check", type=Path, metavar="FOLDER")
    parser.add_argument("--series", choices=SERIES, required=True)
    parser.add_argument("--full", type=Path, required=True, metavar="CONTROL")
    args = parser.parse_args(argv)
    if args.check:
        if args.binary or args.output:
            parser.error("--check cannot include a binary or output folder")
    elif not (args.binary and args.output):
        parser.error("supply BINARY NEW_FOLDER or --check FOLDER")
    series = SERIES[args.series]
    try:
        folder = (args.check or args.output).resolve()
        if not args.check:
            run(args.binary.resolve(), folder, series)
        show(audit(folder, args.full, series))
    except (ValueError, OSError, csv.Error, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
