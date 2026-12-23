"""A new stat grid with full screening, fixed finals and sequential finals."""

from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
import json
from pathlib import Path
import sys
from time import perf_counter
from rating_search import sample, rust, top, WORKERS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.final import verify

ROWS = list(permutations((50, 150, 350, 550)))


def main(sim):
    start = perf_counter()
    predicted = rust(WORKERS, ROWS)
    if set(predicted) != set(range(len(ROWS))):
        raise ValueError("Missing Rust estimates")
    selected = top(predicted)
    run = dict(ratings=ROWS, predicted=predicted, rust_seconds=perf_counter() - start)

    def collect(i, n, seed):
        dps, se = sample(sim, ROWS[i], n, seed)
        return dict(n=n, seed=seed, dps=dps, se=se)

    for mode, budgets, seed in [
        ("fixed", (10000,), 7310000),
        ("adaptive", (500, 2000, 10000), 7320000),
        ("full", (10000,), 7330000),
    ]:
        if mode == "full":
            start = perf_counter()
            with ThreadPoolExecutor(WORKERS) as pool:
                screen = list(
                    pool.map(lambda i: collect(i, 3000, 7340000 + i), range(len(ROWS)))
                )
            run["screen"] = screen
            selected = top({i: x["dps"] for i, x in enumerate(screen)})
            run["screen_seconds"] = perf_counter() - start
        result = verify(selected, collect, budgets, seed)
        print(
            mode,
            selected,
            result["seconds"],
            result["fights"],
            result["winner"],
            result["remaining"],
            flush=True,
        )
        run[mode] = result
    Path("adaptive_ratings.json").write_text(json.dumps(run, indent=2) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
