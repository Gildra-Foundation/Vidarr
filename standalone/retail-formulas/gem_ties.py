"""Fresh SimC confirmation of unresolved MID2 finalists, outside both timed searches."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys
from time import perf_counter
import gem_grid as g
from retail_search.final import Sample
from retail_search.quality import finalist_losses

PROFILE = "MID2"
APPROACH = __name__ == "__main__" and "--approach" in sys.argv
PACK = __name__ == "__main__" and "--pack" in sys.argv
if PACK and APPROACH:
    raise ValueError("Unsupported movement in pack probe")
OUTPUT = Path(
    "pack5_MID2_ties.json"
    if PACK
    else "approach_MID2_ties.json" if APPROACH else "gems_MID2_ties.json"
)
N = 20000
SEED = 64000000 if PACK else 39000000 if APPROACH else 28000000


def finalists():
    grids = [
        json.loads(g.path(PROFILE, m, APPROACH, 5 if PACK else 1).read_text())
        for m in g.MODES
    ]
    if any(list(map(tuple, d["rows"])) != g.rows(PROFILE) for d in grids):
        raise ValueError("Grid")
    return sorted(set().union(*(d["final"]["remaining"] for d in grids)))


def sample(i):
    grid = g.rows(PROFILE)
    gem, *hands = grid[i]
    batch = g.PROFILES[PROFILE]
    return batch.sample(
        batch.ROWS.index(tuple(hands)),
        N,
        SEED + i,
        gem=gem,
        approach=APPROACH,
        targets=5 if PACK else 1,
    )


def report(data):
    keys = finalists()
    samples = {}
    if list(map(int, data["samples"])) != keys or not 0 < data["seconds"] < float(
        "inf"
    ):
        raise ValueError("Unexpected finalists or time")
    for i in keys:
        d = data["samples"][str(i)]
        if (d["n"], d["seed"]) != (N, SEED + i):
            raise ValueError("Confirmation trials")
        samples[i] = Sample.from_simc(N, d["dps"], d["se"])
    print("seconds", data["seconds"])
    for i, bounds in finalist_losses(samples).items():
        print(i, samples[i], bounds)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] not in ("--approach", "--pack"):
        keys = finalists()
        if len(keys) < 2:
            raise ValueError("No tie")
        start = perf_counter()
        with ThreadPoolExecutor(5 if APPROACH else 4) as pool:
            samples = dict(zip(keys, pool.map(sample, keys), strict=True))
        OUTPUT.write_text(
            json.dumps(
                dict(samples=samples, seconds=perf_counter() - start),
                indent=2,
                allow_nan=False,
            )
            + "\n"
        )
    report(json.loads(OUTPUT.read_text()))
