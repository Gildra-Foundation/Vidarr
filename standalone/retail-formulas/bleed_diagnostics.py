"""Re-estimate large residuals and near-cutoff scores without changing the search."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from math import hypot, isfinite
import json
from pathlib import Path
from rage_search import BLEED_GRID, predict, simulate


def selected():
    search = json.loads(Path(BLEED_GRID.path).read_text())
    model = search["hybrid"]["scores"]
    ref = search["full"]["scores"]
    misses = {
        int(i) for i, s in model.items() if abs(s["dps"] / ref[i]["dps"] - 1) > 0.005
    }
    ids = sorted(
        misses.union(
            search["hybrid"]["final"]["shortlist"], search["full"]["final"]["shortlist"]
        )
    )
    return ids


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--simc")
    args = parser.parse_args()
    ids = selected()
    grid = replace(BLEED_GRID, seed=3102401)
    n = 20000
    path = Path("bleed_diagnostics.json")
    if args.replay:
        rows = predict(ids, grid=grid, trials=n)
        if path.exists() and rows != json.loads(path.read_text())["scores"]:
            raise ValueError("Rust replay differs")
        path.write_text(
            json.dumps(dict(ids=ids, scores=rows), indent=2, allow_nan=False) + "\n"
        )
    data = json.loads(path.read_text())
    if data["ids"] != ids:
        raise ValueError("Mismatched selection")
    ties = json.loads(Path("bleed_ties.json").read_text())
    confirmed = {row["id"]: row for row in ties["scores"]}
    missing = sorted(set(ids) - confirmed.keys())
    file = Path("bleed_recheck.json")
    if args.simc:

        def collect(i):
            return dict(id=i, **simulate(args.simc, i, 10000, 9600000 + i, BLEED_GRID))

        with ThreadPoolExecutor(4) as pool:
            refs = list(pool.map(collect, missing))
        file.write_text(json.dumps(refs, indent=2, allow_nan=False) + "\n")
    for i, row in zip(missing, json.loads(file.read_text()), strict=True):
        if row["id"] != i:
            raise ValueError("Reference ID mismatch")
        confirmed[i] = row
    for i, score in zip(ids, data["scores"], strict=True):
        if (score["seed"], score["n"]) != (grid.seed, n) or not (
            0 < score["dps"] < float("inf")
            and isfinite(score["se"])
            and score["se"] >= 0
        ):
            raise ValueError("Invalid sample")
        ref = confirmed[i]
        expected = (10000, 9600000 + i) if i in missing else (40000, 9140000 + i)
        if (ref["n"], ref["seed"]) != expected or not (
            0 < ref["dps"] < float("inf") and 0 <= ref["se"] < float("inf")
        ):
            raise ValueError("Unexpected SimC sample")
        error = 100 * (score["dps"] / ref["dps"] - 1)
        se = 100 * hypot(score["se"], ref["se"]) / ref["dps"]
        print(i, round(score["dps"], 2), ref["n"], round(error, 4), round(se, 4))


if __name__ == "__main__":
    main()
