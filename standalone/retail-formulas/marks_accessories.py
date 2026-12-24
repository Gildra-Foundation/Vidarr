"""Guillotine and Ula'tek on MID2 Sentinel. Only static slots enter Rust."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import marks_mastery as a
from marks_mastery import m, w, z

SEED = 349000000
REFERENCE = Path("tests/marks_mid2_accessories.json")
TRINKETS = ("trinket2", "trinket1")
EXTRA = ("guillotine", "devour_morsel")
ITEMS = (
    "zuljins_guillotine_technique,id=270173,ilevel=344",
    "voracious_heart_of_ulatek,id=270175,ilevel=344",
)


def slots(count):
    gear = z.load_cache()["rest"]
    if count not in (1, 2) or tuple(gear[k]["item"] for k in TRINKETS) != ITEMS:
        raise ValueError("Unsupported trinkets")
    return {k: gear[k] for k in TRINKETS[:count]}


def sample(sim, cache, k, n, seed, count):
    i, r = a.GRID[k]
    row = m.sample(sim, cache, i, n, seed, r, slots(count), w.NAMES + EXTRA[:count])
    row["trinkets"] = count
    return row


def capture(sim):
    cache = m.load()
    width = len(w.BOWS)
    with ThreadPoolExecutor(4) as pool:
        data = list(
            pool.map(
                lambda k: sample(sim, cache, k % width, w.N, SEED + k, 1 + k // width),
                range(2 * width),
            )
        )
    REFERENCE.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
