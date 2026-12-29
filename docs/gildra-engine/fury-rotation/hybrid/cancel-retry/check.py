"""Paired, deterministic comparison. Archived scores are reference outputs only."""

import csv
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parent
GEAR = {
    "pinned": ("party-market", 634577, 7458831),
    "equipped": ("equipped-market", 921753, 11855249),
}
ACTORS = ("Mid1", "Mid2")
MODES = ("plate", "control")
EXTRA = [1270039 + 1039 * i for i in range(16)]


def require(condition, label):
    if not condition:
        raise ValueError(label)


def read(path):
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    keys = [(r["profile"], r["gear"], int(r["seed"]), int(r["groups"])) for r in rows]
    require(
        keys
        == [
            (actor, gear, seed, groups)
            for actor in ACTORS
            for gear, (_, plate, control) in GEAR.items()
            for seed, groups in [
                (plate, 4096),
                (control, 4096),
                *[(s, 256) for s in EXTRA],
            ]
        ],
        "missing or reordered case",
    )
    for r in rows:
        for k in ("dps", "se"):
            require(0 < float(r[k]) < math.inf, k)
        for k in ("bloodbath", "crushing_blow", "execute", "other"):
            require(0 <= int(r[k]), k)
    return dict(zip(keys, rows, strict=True))


def reference(before):
    counts = {}
    for gear, (directory, plate, control) in GEAR.items():
        folder = ROOT.parent / directory / "runs"
        for mode, seed in zip(MODES, [plate, control], strict=True):
            stage = "checked" if mode == "plate" else "control"
            for path in sorted(folder.glob(mode + "-*.json")):
                reports = json.loads(path.read_text())
                require(len(reports) % 3 == 0, path)
                for i, job in enumerate(reports):
                    if i % 3 == 0:
                        continue
                    profile = ACTORS[i % 3 - 1]
                    report = job[stage]
                    require((report["seed"], report["groups"]) == (seed, 4096), path)
                    (baseline,) = [
                        row for row in report["ranking"] if row["index"] == 0
                    ]
                    key = (profile, gear, seed, 4096)
                    for k in ("dps", "se"):
                        require(
                            float(before[key][k]) == baseline[k],
                            (key, path, k, baseline[k], before[key][k]),
                        )
                    counts[key] = counts.get(key, 0) + 1
    require(len(counts) == 8, "archived series")
    return counts


def check(root):
    before, after = [read(root / f"{side}.csv") for side in ("before", "after")]
    n = reference(before)
    require(sum(n.values()) == 82, "archive coverage")
    for data in (before, after):
        for label in ("bloodbath", "execute", "other"):
            require(not any(int(r[label]) for r in data.values()), label)
        require(
            sum(int(r["crushing_blow"]) for r in data.values()) == 35,
            "cancelled Crushing Blow",
        )
    for k in before:
        if not int(before[k]["crushing_blow"]):
            require(before[k] == after[k], (k, "unaffected forecast"))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "profile gear series observations archived_rows dps_before dps_after delta_dps delta_pct half95_dps cancelled_before cancelled_after".split()
    )

    def emit(profile, gear, tag, keys):
        old = [float(before[k]["dps"]) for k in keys]
        new = [float(after[k]["dps"]) for k in keys]
        shifts = [b - a for a, b in zip(old, new, strict=True)]
        x, y, d = map(statistics.mean, (old, new, shifts))
        width = f"{2.13145*statistics.stdev(shifts)/4:.8f}" if len(keys) == 16 else ""
        counts = [
            sum(
                int(rows[k][label])
                for label in ("bloodbath", "crushing_blow", "execute", "other")
                for k in keys
            )
            for rows in [before, after]
        ]
        writer.writerow(
            [
                profile,
                gear,
                tag,
                len(keys),
                sum(n.get(k, 0) for k in keys),
                f"{x:.8f}",
                f"{y:.8f}",
                f"{d:.8f}",
                f"{100*d/x:.8f}",
                width,
                *counts,
            ]
        )

    for profile in ACTORS:
        for gear, (_, plate, control) in GEAR.items():
            for mode, s in zip(MODES, [plate, control], strict=True):
                emit(profile, gear, mode, [(profile, gear, s, 4096)])
            emit(profile, gear, "paired", [(profile, gear, s, 256) for s in EXTRA])


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
