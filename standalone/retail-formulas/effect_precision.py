"""One fixed-budget sensitivity study on the same saved exhaustive screen."""

import argparse
import json
from pathlib import Path
from plate_search import EQUIPPED as GRID, predict, sample
from retail_search.audit import audit
from retail_search.quality import measure, slot_gains
from retail_search.search import search

OUTPUT = Path("effect_precision.json")
SEED = 7770000
SIM_SEED = 12200000
LIMITS = (500, 2000, 10000)
N = 1600
BASE = 6400


def score(keys):
    # The denominator of every reported gain deserves a lower sampling error.
    # Run an ordinary full candidate pass and replace only the baseline estimate.
    keys = list(keys)
    scores = predict(keys, GRID, trials=N, seed=SEED)
    scores[keys.index(0)] = predict([0], GRID, trials=BASE, seed=SEED)[0]
    return scores


def reference():
    doc = json.loads(GRID.output.read_text())
    if list(map(tuple, doc["rows"])) != GRID.rows or doc["seconds"] != GRID.seconds:
        raise ValueError("Reference grid")
    ref = doc["full"]
    ref["scores"] = {int(k): v for k, v in ref["scores"].items()}
    seed, limits = GRID.runs["full"]
    if list(ref["scores"]) != list(range(len(GRID.rows))) or any(
        (r["n"], r["seed"]) != (3000, seed + i) for i, r in ref["scores"].items()
    ):
        raise ValueError("Invalid reference sample")
    if (
        sorted(ref["scores"], key=lambda k: -ref["scores"][k]["dps"])[:5]
        != ref["final"]["shortlist"]
    ):
        raise ValueError("Reference shortlist")
    audit(ref["final"], limits, seed + len(GRID.rows))
    return ref


def report(result, replay):
    ref = reference()
    scores = result["scores"] = {int(k): v for k, v in result["scores"].items()}
    if list(scores) != list(ref["scores"]) or any(
        (r["n"], r["seed"]) != (N if i else BASE, SEED) for i, r in scores.items()
    ):
        raise ValueError("Sample identity")
    if replay and list(scores.values()) != score(scores):
        raise ValueError("Screen changed")
    if (
        sorted(scores, key=lambda k: -scores[k]["dps"])[:5]
        != result["final"]["shortlist"]
    ):
        raise ValueError("Shortlist mismatch")
    audit(result["final"], LIMITS, SIM_SEED + len(GRID.rows), split=True)
    print(
        result["screen_seconds"],
        result["total_seconds"],
        result["final"]["shortlist"],
        result["final"]["remaining"],
    )
    print(measure(result, ref, 0))
    for axis, slot in enumerate(("weapon_order", *GRID.slots)):
        print(slot, *slot_gains(result, ref, dict(enumerate(GRID.rows)), axis))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--simc")
    args = parser.parse_args()
    if args.simc:
        result = search(
            range(len(GRID.rows)),
            score,
            lambda i, n, s: sample(args.simc, i, n, s, GRID),
            seed=SIM_SEED,
            budgets=LIMITS,
            reference_n=3000,
            workers=4,
            split=True,
        )
        report(result, False)
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    else:
        report(json.loads(OUTPUT.read_text()), True)
