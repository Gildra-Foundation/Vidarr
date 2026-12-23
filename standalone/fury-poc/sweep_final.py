"""Recheck the leaders on independent seeds and repeat the original axe tests."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
import json
from math import hypot
import sys
from gear_check import measure
from offline import load
from sweep import grid


def finalists(sim, rust):
    selected = []
    for profile in ("Elkardia", "MID1", "MID2"):
        for data in (sim, rust):
            keys = [key for key in data if key.startswith(profile + "-")]
            selected.extend(
                sorted(keys, key=lambda k: data[k]["dps"], reverse=True)[:2]
            )
    selected.extend(["MID2-base-base", "MID2-base-249671_344", "MID2-base-251117_344"])
    return list(dict.fromkeys(selected))


def outliers(sim, rust):
    selected = []
    for key, sample in sim.items():
        base = key.split("-")[0] + "-base-base"
        ds = sample["dps"] / sim[base]["dps"] - 1
        dr = rust[key]["dps"] / rust[base]["dps"] - 1
        half = 1.96 * hypot(sample["se"], sim[base]["se"]) / sim[base]["dps"]
        if abs(ds - dr) > 0.005 or (abs(ds) > half and ds * dr < 0):
            selected.extend([base, key])
    return list(dict.fromkeys(selected))


if __name__ == "__main__":
    sim, rust, *flags = sys.argv[1:]
    if flags not in ([], ["--outliers"]):
        raise ValueError(flags)
    select = outliers if flags else finalists
    cache = load(Path("inputs/sweep-cache.json"))
    names = select(
        *(json.loads(Path(f"sweep_{e}.json").read_text()) for e in ("simc", "rust"))
    )
    data = dict(grid())
    print(names, flush=True)
    run = partial(measure, cache=cache, sim=sim, rust=rust, fights=2500)
    start = 4100000 if flags else 4000000
    with ThreadPoolExecutor(4 if flags else 6) as pool:
        result = dict(pool.map(run, enumerate(((k, data[k]) for k in names), start)))
    Path("sweep_outliers.json" if flags else "sweep_final.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
