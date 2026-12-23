"""Repeat the Rust shortlist, then time fixed and sequential SimC verification."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from time import perf_counter
import json
import sys
from hybrid import PROFILES, WORKERS, grid, load, rust_score, simulate, top

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.final import verify


def main(sim, rust):
    all_gear = [(i, k, d) for i, (k, d) in enumerate(grid())]
    for j, name in enumerate(PROFILES):
        candidates = [c for c in all_gear if c[1].startswith(name + "-")]
        old = json.loads(Path(f"hybrid_{name}.json").read_text())
        data = {k: d for _, k, d in candidates}
        if len(data) != 117:
            raise ValueError(name)
        start = perf_counter()
        score = partial(
            rust_score, binary=rust, cache=load(Path("inputs/sweep-cache.json"))
        )
        with ThreadPoolExecutor(WORKERS) as pool:
            scores = dict(pool.map(score, candidates))
        selected = top(scores)
        run = dict(
            screen_seconds=perf_counter() - start,
            shortlist=selected,
            previous_full_winner=old["full"]["winner"],
        )
        if selected != old["hybrid"]["shortlist"]:
            raise ValueError("Rust shortlist changed")

        def collect(key, n, seed):
            return simulate(sim, key, data[key], seed, n)[1]

        modes = [("adaptive", (250, 750, 2500), 7100000), ("fixed", (2500,), 7200000)]
        for mode, limits, seed in (reversed(modes) if j % 2 else modes):
            run[mode] = verify(selected, collect, limits, seed + j * 100)
            r = run[mode]
            print(
                name,
                mode,
                r["seconds"],
                r["fights"],
                r["winner"],
                r["remaining"],
                flush=True,
            )
        Path(f"adaptive_{name}.json").write_text(json.dumps(run, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
