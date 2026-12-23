"""Recheck the original 48 candidates after changes to the Fury queue."""

import json
from pathlib import Path
import sys
from rage_search import BASE_GRID, WORKERS, predict, simulate, search
from retail_search.audit import audit

SEED = 8410000
BUDGETS = (500, 2000, 10000)
PATH = Path("rage_regression.json")


def check(run, replay=False):
    data = json.loads(Path(BASE_GRID.path).read_text())
    if data["rows"] != list(map(list, BASE_GRID.rows)):
        raise ValueError("Changed baseline inputs")
    ids = range(len(BASE_GRID.rows))
    rows = [run["scores"][str(i)] for i in ids]
    if replay and predict(ids) != rows:
        raise ValueError("Regression score mismatch")
    top = sorted(ids, key=lambda i: -rows[i]["dps"])[:5]
    final = run["final"]
    if top != final["shortlist"] or run["method"] != "model":
        raise ValueError("Bad shortlist")
    audit(final, BUDGETS, SEED + len(ids))
    print("shortlist", top, "winner", final["winner"], "resolved", final["resolved"])
    print("historical full SimC winner", data["full"]["final"]["winner"])
    for mode in ("hybrid", "full"):
        ref = data[mode]["scores"]
        errors = [
            abs(row["dps"] / ref[str(i)]["dps"] - 1) * 100 for i, row in enumerate(rows)
        ]
        print(mode, "max change %", max(errors))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        check(json.loads(PATH.read_text()), replay=True)
    else:

        def collect(i, n, seed):
            return simulate(sys.argv[1], i, n, seed)

        run = search(
            range(len(BASE_GRID.rows)),
            predict,
            collect,
            seed=SEED,
            budgets=BUDGETS,
            reference_n=3000,
            workers=WORKERS,
        )
        raw = json.dumps(run, indent=2, allow_nan=False)
        check(json.loads(raw))
        PATH.write_text(raw + "\n")
