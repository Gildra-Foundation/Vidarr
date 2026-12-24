"""Recompute search quality and replay SimC eliminations from archived samples."""

import argparse
import json
from pathlib import Path
from statistics import mean
from rage_search import (
    BASE_GRID,
    BERSERK_GRID,
    MID1_GRID,
    DEMISE_GRID,
    GRIDS,
    STORM_GRID,
    TRIALS,
    predict,
)
import sys
from retail_search.audit import audit
from retail_search.quality import measure


def report(data, grid=BASE_GRID):
    if (
        data.get("native", False) != grid.native
        or data.get("seconds", 210) != grid.seconds
    ):
        raise ValueError("Unexpected encounter or APL")
    if data.get("execute", False) != grid.execute:
        raise ValueError("Unexpected policy")
    if data.get("talents") != grid.export():
        raise ValueError("Unexpected talent export")
    if data.get("ranked_spec", []) != grid.ranked_args():
        raise ValueError("Unexpected talent ranks")
    if tuple(data.get("entries", ())) != grid.entries:
        raise ValueError("Unexpected talents")
    if data["rows"] != list(map(list, grid.rows)):
        raise ValueError("Unexpected grid")
    estimates = []
    for mode, method, n, seed, budgets in [
        ("hybrid", "model", TRIALS, 8110000, (500, 2000, 10000)),
        ("full", "reference", 3000, 8120000, (10000,)),
    ]:
        seed += grid.offset
        run = data[mode]
        scores = run["scores"]
        if len(scores) != len(grid.rows) or run["method"] != method:
            raise ValueError(mode)
        values = []
        for i in range(len(grid.rows)):
            row = scores[str(i)]
            if (row["n"], row["seed"]) != (
                n,
                grid.seed if mode == "hybrid" else seed + i,
            ) or not (0 < row["dps"] < float("inf") and 0 <= row["se"] < float("inf")):
                raise ValueError((mode, i))
            values.append(row["dps"])
        estimates.append(values)
        final = run["final"]
        if (
            sorted(range(len(values)), key=lambda i: -values[i])[:5]
            != final["shortlist"]
        ):
            raise ValueError("Wrong shortlist")
        audit(
            final,
            budgets,
            seed + len(values),
            split=(grid.native or grid is DEMISE_GRID) and mode == "hybrid",
        )
        if not (
            0 < run["screen_seconds"]
            and run["screen_seconds"] + final["seconds"]
            <= run["total_seconds"]
            < float("inf")
        ):
            raise ValueError("Timing")
        print(
            mode,
            final["shortlist"],
            final["winner"],
            final["resolved"],
            run["total_seconds"],
        )
    audit(data["fixed"], (10000,), 8130000 + grid.offset)
    if data["fixed"]["shortlist"] != data["hybrid"]["final"]["shortlist"]:
        raise ValueError("Fixed finalists")
    print("fixed", data["fixed"]["winner"], data["fixed"]["resolved"])
    a, b = estimates
    hands = len(grid.rows) // 2
    pairs = range(hands)
    for name, errors in [
        ("DPS %", [abs(x / y - 1) * 100 for x, y in zip(a, b)]),
        ("gain pp", [abs(x / a[0] - y / b[0]) * 100 for x, y in zip(a[1:], b[1:])]),
        (
            "swap pp",
            [abs(a[i + hands] / a[i] - b[i + hands] / b[i]) * 100 for i in pairs],
        ),
    ]:
        print(name, mean(errors), max(errors))
    print(
        "same hand",
        sum((a[i + hands] - a[i]) * (b[i + hands] - b[i]) > 0 for i in pairs),
    )
    hybrid = data["hybrid"]
    full = data["full"]

    # JSON object keys are strings while shortlist IDs are numbers.
    def numeric(run):
        return dict(run, scores={int(k): v for k, v in run["scores"].items()})

    print(measure(numeric(hybrid), numeric(full), 0))
    top = hybrid["final"]["shortlist"]
    exhaustive = full["final"]["shortlist"]
    print(
        "shortlist overlap",
        len(set(top).intersection(exhaustive)),
        "same order",
        top == exhaustive,
    )
    print(
        "all remaining reference leaders retained",
        set(full["final"]["remaining"]).issubset(top),
    )
    errors = [abs(x / y - 1) * 100 for x, y in zip(a, b)]
    worst = max(range(len(errors)), key=errors.__getitem__)
    print("DPS above 0.5%", sum(e > 0.5 for e in errors), "worst ID", worst)
    for name, run, elapsed in [
        ("adaptive", hybrid["final"], hybrid["total_seconds"]),
        ("fixed", data["fixed"], hybrid["screen_seconds"] + data["fixed"]["seconds"]),
    ]:
        resolved = run["resolved"] and full["final"]["resolved"]
        print(
            name,
            "seconds",
            elapsed,
            "ratio",
            full["total_seconds"] / elapsed,
            "confirmed match",
            run["winner"] == full["final"]["winner"] if resolved else "unresolved",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "grid",
        nargs="?",
        choices=(
            "charges",
            "execute",
            "storm",
            "demise",
            "native",
            "frenzy",
            "bleeds",
            "berserk",
            "mid1",
        ),
    )
    parser.add_argument("--replay-model", action="store_true")
    args = parser.parse_args()
    grid = GRIDS[(args.grid,) if args.grid else ()]
    if args.replay_model and grid is BASE_GRID:
        parser.error("Use rage_regression.py to replay the updated 48-set model")
    data = json.loads(Path(grid.path).read_text())
    report(data, grid)
    if args.replay_model:
        rows = predict(range(len(grid.rows)), grid=grid)
        expected = [data["hybrid"]["scores"][str(i)] for i in range(len(grid.rows))]
        if grid in (MID1_GRID, BERSERK_GRID) and rows != expected:
            from rounding_replay import PATH, report as floor_report

            expected = json.loads(PATH.read_text())[grid.path]
            floor_report(grid, expected)
        if grid is STORM_GRID and rows != expected:
            from storm_replay import PATH, report as replay_report

            replay = json.loads(PATH.read_text())
            replay_report(data, replay)
            expected = replay["current"]
        for i, (row, saved) in enumerate(zip(rows, expected, strict=True)):
            if row != saved:
                raise ValueError(f"Rust score differs at {grid.path} row {i}")
        print("replayed Rust scores", len(rows))
        if grid is BERSERK_GRID:
            imported = predict(
                range(len(grid.rows)), grid=grid, talent_file="tests/berserk.simc"
            )
            if imported != rows:
                raise ValueError("Exported and explicit ranks disagree")
            print("replayed imported talents", len(imported))
