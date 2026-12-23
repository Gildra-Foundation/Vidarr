"""Recheck the leaders on independent seeds and repeat the original axe tests."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
import json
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


if __name__ == "__main__":
    sim, rust = sys.argv[1:]
    cache = load(Path("inputs/sweep-cache.json"))
    names = finalists(
        *(json.loads(Path(f"sweep_{e}.json").read_text()) for e in ("simc", "rust"))
    )
    data = dict(grid())
    print(names, flush=True)
    run = partial(measure, cache=cache, sim=sim, rust=rust, fights=2500)
    with ThreadPoolExecutor(6) as pool:
        result = dict(pool.map(run, enumerate(((k, data[k]) for k in names), 4000000)))
    Path("sweep_final.json").write_text(json.dumps(result, indent=2) + "\n")
