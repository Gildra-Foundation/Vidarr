"""Arcane Mastery controls on fully socketed MID2 mail with no trinkets."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import marks_armor as m
from marks_armor import w, z

RANKS = (8041, 8040, 0)
GRID = [(i, r) for r in RANKS for i in range(len(w.BOWS))]
REFERENCE = Path("tests/marks_mid2_mastery.json")
SEED = 345000000


def sample(sim, cache, k, n, seed):
    i, r = GRID[k]
    return m.sample(sim, cache, i, n, seed, r)


def capture(sim):
    cache = m.load()
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                lambda k: sample(sim, cache, k, w.N, SEED + k), range(len(w.BOWS) * 2)
            )
        )
    REFERENCE.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
