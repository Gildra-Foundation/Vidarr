"""Measure sensitivity to the common random stream without changing the search."""

import json
from pathlib import Path
from statistics import mean
import sys
from dataclasses import replace
from rage_search import predict, CHARGE_GRID

GRID = replace(CHARGE_GRID, seed=931234)


def compare(scores):
    doc = json.loads(Path(GRID.path).read_text())
    if doc["rows"] != list(map(list, GRID.rows)) or len(scores) != len(GRID.rows):
        raise ValueError("Unexpected rows")
    full = doc["full"]["scores"]
    for title, rows in [
        ("screen", list(doc["hybrid"]["scores"].values())),
        ("repeat", scores),
    ]:
        err = [100 * (r["dps"] / full[str(i)]["dps"] - 1) for i, r in enumerate(rows)]
        print(title, "max", max(map(abs, err)), "mean", mean(map(abs, err)))
        for rating in sorted(set(r[2] for r in GRID.rows)):
            subset = [
                e for e, row in zip(err, GRID.rows, strict=True) if row[2] == rating
            ]
            print(
                rating,
                round(mean(subset), 4),
                round(min(subset), 4),
                round(max(subset), 4),
            )


if __name__ == "__main__":
    path = Path("charge_resample.json")
    if len(sys.argv) > 1:
        scores = predict(range(len(GRID.rows)), grid=GRID, trials=8000)
        path.write_text(json.dumps(scores, indent=2, allow_nan=False) + "\n")
    scores = json.loads(path.read_text())
    if any((s["n"], s["seed"]) != (8000, GRID.seed) for s in scores):
        raise ValueError("Wrong sample")
    compare(scores)
