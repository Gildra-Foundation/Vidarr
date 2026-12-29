"""Audit all six profile and gear combinations before summarising paired changes."""

import csv
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
GEAR = {"pinned": (634577, 7458831), "equipped": (921753, 11855249)}
PROFILES = ("Elkardia", "Mid1", "Mid2")
EXTRA = [(1270039 + 1039 * i, 256) for i in range(16)]


def require(condition, label):
    if not condition:
        raise ValueError(label)


def read(path, actors=PROFILES):
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    keys = [(r["profile"], r["gear"], int(r["seed"]), int(r["groups"])) for r in rows]
    require(
        keys
        == [
            (actor, gear, seed, n)
            for actor in actors
            for gear, (first, second) in GEAR.items()
            for seed, n in [(first, 4096), (second, 4096), *EXTRA]
        ],
        f"missing or reordered case in {path}",
    )
    for r in rows:
        for k in ("dps", "se"):
            require(0 < float(r[k]) < math.inf, k)
    return dict(zip(keys, rows, strict=True))


def main(root):
    before, after = [read(root / f"{side}.csv") for side in ("before", "after")]
    for key, row in read(HERE.parent / "cancel-retry/after.csv", PROFILES[1:]).items():
        require(all(row[k] == before[key][k] for k in ("dps", "se")), key)
    print(
        "profile,gear,groups,rb_before,cb_before,rb_after,cb_after,changed,mean_dps_change,max_abs_dps_change"
    )
    for actor in PROFILES:
        for gear in GEAR:
            total = 0
            counts = [0] * 4
            differences = []
            weighted = []
            for key, a in before.items():
                if key[:2] != (actor, gear):
                    continue
                b = after[key]
                hits = [
                    int(row[k])
                    for row in (a, b)
                    for k in ("raging_blow", "crushing_blow")
                ]
                require(min(hits) >= 0, key)
                counts = [x + y for x, y in zip(counts, hits, strict=True)]
                if not any(hits):
                    require(a == b, key)
                delta = float(b["dps"]) - float(a["dps"])
                total += key[-1]
                differences.append(abs(delta))
                weighted.append(delta * key[-1])
            print(
                actor,
                gear,
                total,
                *counts,
                sum(d > 0 for d in differences),
                f"{math.fsum(weighted) / total:+.12f}",
                f"{max(differences):.12f}",
                sep=",",
            )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
