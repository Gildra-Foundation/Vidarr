"""Sensitivity to model and finalist seeds. All runs share a single reference."""

import argparse
import json
from pathlib import Path
import marks_armor as m
from marks_armor import z, w

SEEDS = (339000000, 340000000, 341000000)
N = 2400
OUTPUT = Path("tests/marks_mid2_armor_budget.json")


def run(sim, cache, seed):
    return z.search(
        range(len(m.GRID)),
        lambda keys: m.rust(cache, keys, N, seed - 1),
        lambda k, n, s: m.sample(sim, cache, k, n, s),
        seed=seed,
        budgets=z.BUDGETS,
        reference_n=3000,
        workers=4,
    )


def replay(cache, controls, records):
    if (
        controls["cache"] != cache
        or controls["grid"] != json.loads(json.dumps(m.GRID))
        or list(records) != list(map(str, SEEDS))
    ):
        raise ValueError("Unexpected reduced-budget control")
    for seed in SEEDS:
        data = dict(reference=controls["reference"], model=records[str(seed)])
        q = z.audit_search(
            data,
            range(len(m.GRID)),
            dict(reference=m.SEEDS["reference"], model=seed),
            lambda k: w.BOWS[m.GRID[k][0]],
            lambda keys, n, s: m.rust(cache, keys, n, s),
            trials=N,
        )
        print(seed, q, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    args = parser.parse_args()
    cache = m.load()
    controls = json.loads(m.DIRECT.read_text())
    if args.sim:
        results = {seed: run(args.sim, cache, seed) for seed in SEEDS}
        OUTPUT.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    replay(cache, controls, json.loads(OUTPUT.read_text()))
