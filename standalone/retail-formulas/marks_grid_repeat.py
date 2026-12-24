"""Recheck the 48-candidate ring search at the next predeclared budget."""

from pathlib import Path
import json
import marks_consumable_grid as g

OUTPUT = Path("tests/marks_mid2_grid_repeat.json")
SEEDS = (364000000, 365000000, 366000000)
N = 1200


def capture(sim, cache):
    data = {}
    for seed in SEEDS:
        row = g.z.search(
            range(len(g.m.GRID)),
            lambda keys: g.score(cache, keys, N, seed - 1),
            lambda k, n, s: g.sample(sim, cache, k, n, s),
            seed=seed,
            budgets=g.z.BUDGETS,
            reference_n=3000,
            workers=4,
        )
        data[seed] = row
        print(seed, row["total_seconds"], row["final"]["remaining"], flush=True)
    OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    args = parser.parse_args()
    cache = g.m.load()
    if args.sim:
        capture(args.sim, cache)
    original = json.loads(g.OUTPUT.read_text())
    rows = json.loads(OUTPUT.read_text())
    if set(rows) != set(map(str, SEEDS)):
        raise ValueError("Incomplete repeats")
    for seed in SEEDS:
        data = dict(original, model=rows[str(seed)])
        print(g.replay(data, cache, dict(g.SEEDS, model=seed), N))
