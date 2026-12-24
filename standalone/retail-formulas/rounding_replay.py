"""Re-score the same mixed weapon candidates after the attribute flooring fix."""

from dataclasses import replace
import json
from pathlib import Path
from statistics import mean
from rage_search import BERSERK_GRID, MID1_GRID, predict, TRIALS
from retail_search.refine import shortlist

PATH = Path("strength_floor.json")


def report(grid, rows):
    data = json.loads(Path(grid.path).read_text())
    original = data["hybrid"]
    if data["rows"] != list(map(list, grid.rows)) or len(rows) != len(grid.rows):
        raise ValueError("Wrong gear grid")
    if any(
        (row["n"], row["seed"]) != (TRIALS, grid.seed)
        or not (row["dps"] > 0 and row["se"] >= 0)
        for row in rows
    ):
        raise ValueError("Wrong samples")
    top = sorted(range(len(rows)), key=lambda i: -rows[i]["dps"])[:5]
    print(grid.path, top, flush=True)
    if top != original["final"]["shortlist"]:
        raise ValueError("Ordered finalists changed. A new SimC final is required")
    model = [row["dps"] for row in rows]
    reference = [data["full"]["scores"][str(i)]["dps"] for i in range(len(rows))]
    delta = [abs(100 * (x / y - 1)) for x, y in zip(model, reference)]
    gain = [
        abs(100 * (x / model[0] - y / reference[0]))
        for x, y in zip(model[1:], reference[1:])
    ]
    print(
        "DPS mean, max",
        mean(delta),
        max(delta),
        "gain mean, max",
        mean(gain),
        max(gain),
        flush=True,
    )


def measure():
    output = {}
    for grid in (MID1_GRID, BERSERK_GRID):
        rows = predict(range(len(grid.rows)), grid=grid)
        output[grid.path] = rows
        report(grid, rows)
    scores = dict(enumerate(output[BERSERK_GRID.path]))
    top, refined = shortlist(
        scores,
        lambda ids: predict(ids, grid=replace(BERSERK_GRID, seed=5102401), trials=4000),
    )
    print("refined", top, len(refined), flush=True)
    if top != json.loads(Path("berserk_refine.json").read_text())["top"]:
        raise ValueError("Repeat the refined SimC final")
    output["refined"] = refined
    PATH.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    measure()
