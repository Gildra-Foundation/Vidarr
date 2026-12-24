"""Variable haste searches with a shared final policy for both screens."""

from itertools import product
import json
from pathlib import Path
import sys
from time import perf_counter
import marks_search as m
from retail_search.search import screen

BASES = {
    "lock": (550, 610, 1000, 240),
    "tensile": (670, 510, 960, 260),
    "calling": (460, 750, 970, 220),
}
BLOCK = 250
LOOKS = (2000, 5000, 10000, 20000, 40000)


def grid(build):
    c, h, mastery, v = BASES[build]
    return [
        [level, c + x, h + y, mastery - x - y - z, v + z]
        for level, x, y, z in product(
            (295, 292, 281), (0, -64, 64, 128), (0, -96, 96, 192), (0, 48)
        )
    ]


def seed(build, method):
    return (
        117000000
        + list(BASES).index(build) * 1000000
        + ("reference", "model").index(method) * 100000
    )


def predict(build, keys):
    rows = grid(build)
    return m.predict_rows([rows[k] for k in keys], build, seed(build, "model") - 1)


def path(build, method, stage):
    return Path(f"mixed_{build}_{method}_{stage}.json")


def rank(sim, build, method):
    rows = grid(build)
    bows = json.loads(m.CACHE.read_text())
    t = perf_counter()
    actual, scores, shortlist = screen(
        range(len(rows)),
        None if method == "reference" else lambda keys: predict(build, keys),
        m.sampler(sim, build, rows, bows),
        seed=seed(build, method),
        reference_n=m.N,
        workers=4,
    )
    result = dict(
        method=actual,
        grid=rows,
        bows=bows,
        talents=m.BUILDS[build],
        scores=scores,
        shortlist=shortlist,
        screen_seconds=perf_counter() - t,
    )
    if actual != method:
        raise ValueError("Unexpected fallback")
    path(build, method, "screen").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(
        build,
        method,
        result["screen_seconds"],
        shortlist,
        [rows[k][2] for k in shortlist],
        flush=True,
    )


if __name__ == "__main__":
    for build in BASES:
        for method in ("reference", "model"):
            rank(sys.argv[1], build, method)
