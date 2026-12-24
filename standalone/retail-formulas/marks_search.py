"""One fixed Marksmanship control. Offline expectation and mandatory SimC final."""

from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import marks_batch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.search import search
from retail_search.audit import audit
from retail_search.quality import measure

LEVELS = (275, 281, 292, 295)
GRID = [(l, *r) for l in LEVELS for r in permutations((1050, 700, 400, 250))]
CACHE = Path("tests/marks_bows.json")
LIMITS = (500, 2000, 10000)
N = 3000
SEEDS = {"hybrid": 72000000, "reference": 73000000}


def bows(sim):
    # Discard all combat observations during item extraction.
    return {
        str(l): list(marks_batch.sample(sim, l, GRID[0][1:], 71900000 + i, 2)[1:3])
        for i, l in enumerate(LEVELS)
    }


def predict(keys):
    data = json.loads(CACHE.read_text())
    lines = []
    for k in keys:
        level, *ratings = GRID[k]
        lines.append(" ".join(map(str, [*data[str(level)], *ratings])))
    out = subprocess.check_output(
        ["target/release/examples/marks_search"],
        input="\n".join(lines) + "\n",
        text=True,
    )
    return [dict(dps=float(x), analytic=True, n=0, se=0) for x in out.splitlines()]


def path(mode):
    return Path(f"marks_{mode}.json")


def run(sim, mode):
    data = json.loads(CACHE.read_text())

    def sample(k, n, seed):
        level, *ratings = GRID[k]
        row = marks_batch.sample(sim, level, ratings, seed, n)
        if list(row[1:3]) != data[str(level)]:
            raise ValueError("Stale bow")
        return dict(n=n, seed=seed, dps=row[-2], se=row[-1])

    r = search(
        range(len(GRID)),
        predict if mode == "hybrid" else None,
        sample,
        seed=SEEDS[mode],
        budgets=LIMITS,
        reference_n=N,
        workers=4,
        split=True,
    )
    path(mode).write_text(
        json.dumps(dict(grid=GRID, bows=data, **r), indent=2, allow_nan=False) + "\n"
    )
    print(
        mode,
        r["screen_seconds"],
        r["total_seconds"],
        r["final"]["shortlist"],
        r["final"]["remaining"],
        flush=True,
    )


def replay(mode):
    r = json.loads(path(mode).read_text())
    scores = {int(k): v for k, v in r["scores"].items()}
    if (
        list(map(tuple, r["grid"])) != GRID
        or r["bows"] != json.loads(CACHE.read_text())
        or list(scores) != list(range(len(GRID)))
    ):
        raise ValueError("Grid")
    if mode == "hybrid":
        if predict(scores) != list(scores.values()):
            raise ValueError("Model replay")
    elif any((v["n"], v["seed"]) != (N, SEEDS[mode] + k) for k, v in scores.items()):
        raise ValueError("Reference sample")
    if sorted(scores, key=lambda k: -scores[k]["dps"])[:5] != r["final"]["shortlist"]:
        raise ValueError("Shortlist")
    audit(r["final"], LIMITS, SEEDS[mode] + len(GRID), split=True)
    r["scores"] = scores
    return r


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(measure(*(replay(m) for m in SEEDS), 0))
    elif sys.argv[2] == "cache":
        CACHE.write_text(json.dumps(bows(sys.argv[1]), indent=2) + "\n")
    else:
        run(sys.argv[1], sys.argv[2])
