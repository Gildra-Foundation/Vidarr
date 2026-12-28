"""Compare saved Snap Induction solvers without running Rust or SimC.

LEGACY contains two forecast files, REACH also contains an external check.
An optional FINAL may use either format. Compare every pair independently.
Only the two forecast processes count towards solver time and peak RSS.
"""

import argparse
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from check_rotation_report import COMPONENTS, require
import measure_fury_snap as snap
from measure_fury_sudden import manifest

# Fixed precision from examples/fury_rotation.rs. Do not infer the tolerance
# from input text, and do not round-trip the predictions through binary float.
IDENTITY = set(
    "profile branch grid heroes execute_phase recklessness avatar thunder_blast "
    "snap_induction flashing_skies".split()
)
DIAGNOSTICS = {"states", "links", "residual"}
SOURCES = {*COMPONENTS, "execute"}
UNIT = {
    **dict.fromkeys({"dps", *(f"{k}_dps" for k in SOURCES)}, Decimal("1e-6")),
    **dict.fromkeys(
        {f"{k}_per_s" for k in SOURCES - {"auto"}}
        | {
            "execute_spend",
            "enrage",
            "idle",
            "generated",
            "refunded",
            "spent",
            "wasted",
        },
        Decimal("1e-8"),
    ),
    **dict.fromkeys(
        snap.blast.BLAST | snap.abandon.EXTRA | snap.study.CLOCKS | {"overlap"},
        Decimal("1e-9"),
    ),
}


@dataclass(frozen=True)
class Run:
    predictions: dict
    seconds: Decimal
    rss: int
    states: int
    links: int
    residual: Decimal


def load(folder, *, reference):
    files = list(snap.SERIES.files.values())
    if reference:
        # Also validate frozen forecasts, actor hashes and the independent
        # report. The external measurements never enter the comparison.
        records, _ = snap.audit(folder)
    else:
        # The manifest helper checks an ordered prefix and a final file.
        # In a prediction-only bundle the final process is the Execute run.
        records = manifest(folder, [folder / files[0]], files[1])
    predictions = snap.predictions(folder)
    require(
        snap.SERIES.prediction_fields(15) == IDENTITY | DIAGNOSTICS | UNIT.keys(),
        "unclassified forecast fields",
    )
    for key, row in predictions.items():
        require(
            Decimal(0) <= Decimal(row["residual"]) <= Decimal("1e-10"),
            f"{key} residual",
        )
    measurements = [r for r in records if r["file"] in files]
    return Run(
        predictions,
        sum(Decimal(r["seconds"]) for r in measurements),
        max(int(r["max_rss_kib"]) for r in measurements),
        sum(int(r["states"]) for r in predictions.values()),
        sum(int(r["links"]) for r in predictions.values()),
        max(Decimal(r["residual"]) for r in predictions.values()),
    )


def compare(before, after):
    require(before.predictions.keys() == after.predictions.keys(), "different cases")
    changes = []
    checked = 0
    for key, a in before.predictions.items():
        b = after.predictions[key]
        # Ignore the synthetic zero Execute columns added at 100% health.
        for field in sorted(snap.SERIES.prediction_fields(key[0]) - DIAGNOSTICS):
            if field in IDENTITY:
                require(a[field] == b[field], f"{key} {field}")
                continue
            checked += 1
            delta = Decimal(b[field]) - Decimal(a[field])
            if delta:
                require(abs(delta) <= UNIT[field], f"{key} {field} changed by {delta}")
                changes.append((key, field, delta))
    return checked, changes


def show(legacy, reach, final=None):
    runs = {
        "legacy": load(legacy, reference=False),
        "reach": load(reach, reference=True),
    }
    if final is not None:
        runs["final"] = load(final, reference=(final / snap.SERIES.reference).exists())
    for name, run in runs.items():
        print(
            f"{name}  {len(run.predictions)} прогнозов  {run.seconds} с  "
            f"пик RSS {run.rss} КиБ  сумма состояний {run.states}  "
            f"сумма связей {run.links}  максимальная невязка {run.residual}"
        )
    for (left, a), (right, b) in combinations(runs.items(), 2):
        checked, changes = compare(a, b)
        print(
            f"{left} → {right}  проверено {checked} значений, различий {len(changes)}  "
            f"ускорение {a.seconds / b.seconds:.4f}×"
        )
        print(
            f"Изменение времени {b.seconds / a.seconds - 1:+.3%}, "
            f"пика RSS {b.rss / a.rss - 1:+.3%}, "
            f"числа состояний {b.states / a.states - 1:+.3%}, "
            f"числа связей {b.links / a.links - 1:+.3%}"
        )
        for (hp, profile, _, snap_on, flash), field, delta in changes:
            print(f"{hp}% {profile} {snap.NAMES[snap_on, flash]}  {field}  {delta:+}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy", type=Path)
    parser.add_argument("reach", type=Path)
    parser.add_argument("final", type=Path, nargs="?")
    args = parser.parse_args()
    show(args.legacy, args.reach, args.final)
