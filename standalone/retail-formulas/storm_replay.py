"""Recompute the storm holdout after introducing independent stack timers."""

from dataclasses import replace
import json
from pathlib import Path
from statistics import mean
import sys
from rage_search import STORM_GRID as grid, predict, simulate, verify
from retail_search.audit import audit

PATH = Path("storm_replay.json")
IDS = range(len(grid.rows))
LIMITS = (500, 2000, 10000)
SEED = 8650000
REPEAT = replace(grid, seed=987709)


def top(scores):
    return sorted(IDS, key=lambda i: -scores[i]["dps"])[:5]


def measure(sim, prior):
    current = predict(IDS, grid=grid)
    data = dict(current=current, repeat=predict(IDS, grid=REPEAT, trials=3200))
    if set(top(current)) != set(prior):

        def collect(i, n, seed):
            return simulate(sim, i, n, seed, grid)

        data["final"] = verify(top(current), collect, LIMITS, SEED)
    return data


def report(archive, data):
    if (
        archive["rows"] != list(map(list, grid.rows))
        or tuple(archive["entries"]) != grid.entries
    ):
        raise ValueError("Wrong combat profile")
    prior = archive["hybrid"]["final"]["shortlist"]
    if set(top(data["current"])) != set(prior):
        final = data["final"]
        if final["shortlist"] != top(data["current"]):
            raise ValueError("Missing new finalists")
        audit(final, LIMITS, SEED)
        print("new final", final["winner"], final["resolved"])
    elif "final" in data:
        raise ValueError("Unexpected final")
    full = [archive["full"]["scores"][str(i)]["dps"] for i in IDS]
    for name, n, seed in [("current", 800, grid.seed), ("repeat", 3200, REPEAT.seed)]:
        scores = data[name]
        if len(scores) != len(IDS) or any(
            (r["n"], r["seed"]) != (n, seed)
            or not (0 < r["dps"] < float("inf") and 0 < r["se"] < float("inf"))
            for r in scores
        ):
            raise ValueError(name)
        dps = [x["dps"] for x in scores]
        delta = [
            abs(100 * (dps[i] / archive["hybrid"]["scores"][str(i)]["dps"] - 1))
            for i in IDS
        ]
        errors = [abs(100 * (dps[i] / full[i] - 1)) for i in IDS]
        gain = [abs(100 * (dps[i] / dps[0] - full[i] / full[0])) for i in IDS if i]
        pairs = len(IDS) // 2
        hands = sum(
            (dps[i + pairs] - dps[i]) * (full[i + pairs] - full[i]) > 0
            for i in range(pairs)
        )
        print(
            name,
            "same hand",
            hands,
            top(scores),
            "changed",
            sum(x > 0 for x in delta),
            "max change",
            max(delta),
            "DPS",
            mean(errors),
            max(errors),
            "gain",
            mean(gain),
            max(gain),
        )


if __name__ == "__main__":
    archive = json.loads(Path(grid.path).read_text())
    if len(sys.argv) == 1:
        report(archive, json.loads(PATH.read_text()))
    else:
        data = measure(sys.argv[1], archive["hybrid"]["final"]["shortlist"])
        report(archive, data)
        PATH.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
