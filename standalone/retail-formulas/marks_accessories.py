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


def score(cache, keys, n, seed, count, sources=False):
    return m.score_gear(
        cache, [a.GRID[k] for k in keys], n, seed, sources, slots(count), EXTRA[:count]
    )


GRID = a.GRID[: len(w.BOWS)]
SEEDS = {"reference": 351000000, "model": 352000000}
OUTPUT = Path("tests/marks_mid2_accessories_search.json")


def evaluate(cache, keys, n, seed):
    return score(cache, keys, n, seed, 2)


def search(sim, cache):
    a.search(sim, cache, GRID, SEEDS, OUTPUT, lambda *args: sample(*args, 2), evaluate)


def replay(data, cache):
    if any(row.get("trinkets") != 2 for row in data["reference"]["scores"].values()):
        raise ValueError("Different trinkets")
    return a.replay(data, cache, GRID, SEEDS, evaluate)


REPEAT = Path("tests/marks_mid2_accessories_repeat.json")
REPEAT_SEED = 353000000
REPEAT_N = 2 * w.N


def repeat(sim, cache):
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                lambda k: sample(sim, cache, k, REPEAT_N, REPEAT_SEED + k, 2),
                range(len(GRID)),
            )
        )
    REPEAT.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")


def compare(actual, reference, count, seed, trials=w.N, ids=w.BOWS):
    a.check_mastery(actual, reference, 8041)
    for x, y in zip(actual, reference, strict=True):
        if y["trinkets"] != count:
            raise ValueError("Wrong trinket combination")
        for key in EXTRA[:count]:
            field = key + "_count"
            if (
                not all(0 < row[field] < float("inf") for row in (x, y))
                or abs(x[field] - y[field]) > 0.1
            ):
                raise ValueError((field, y["id"]))
        if count == 2:
            for field in (
                "devoured_strength_uptime",
                "voracious_heart_of_ulatek_uptime",
            ):
                if (
                    not all(0 < row[field] <= 100 for row in (x, y))
                    or abs(x[field] - y[field]) > 0.5
                ):
                    raise ValueError((field, y["id"]))
    return m.compare(actual, reference, seed, w.NAMES + EXTRA[:count], trials, ids)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--sources", action="store_true")
    group.add_argument("--repeat", action="store_true")
    args = parser.parse_args()
    cache = m.load()
    width = len(GRID)
    if args.sources:
        if args.sim:
            capture(args.sim)
        rows = json.loads(REFERENCE.read_text())
        if len(rows) != 2 * width:
            raise ValueError("Incomplete controls")
        for count in (1, 2):
            start = (count - 1) * width
            results = score(cache, range(width), w.N, 350000000 + start, count, True)
            controls = rows[start : start + width]
            print(
                count,
                z.compare_controls(
                    results, controls, SEED + start, w.NAMES + EXTRA[:count]
                ),
            )
            compare(results, controls, count, SEED + start)
    elif args.repeat:
        if args.sim:
            repeat(args.sim, cache)
        results = score(cache, range(width), REPEAT_N, 354000000, 2, True)
        print(
            compare(results, json.loads(REPEAT.read_text()), 2, REPEAT_SEED, REPEAT_N)
        )
    else:
        if args.sim:
            search(args.sim, cache)
        print(replay(json.loads(OUTPUT.read_text()), cache))
