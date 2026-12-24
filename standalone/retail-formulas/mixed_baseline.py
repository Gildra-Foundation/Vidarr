"""Sensitivity of gain errors to a fresh reference baseline only.

Never feed this diagnostic to the shortlist or change the original screen.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
import sys
import mixed_search as x
from retail_search.quality import slot_gains

OUTPUT = Path("mixed_baseline.json")
BUILDS = (
    "aim3",
    "aim_mid",
    "unstable",
    "kill",
    "quick",
    "volley",
    "salvo",
    "pierce",
    "both_procs",
    "mid2_class",
    "hero_seven",
    "stargazer",
    "moons_blessing",
    "lunar_storm",
    "radiant_edge",
)
N = 40000


def setup(build):
    return dict(
        build=build,
        ratings=x.grid(build)[0],
        bow=json.loads(x.m.CACHE.read_text())["295"],
        talents=x.m.BUILDS[build],
        seed=212000000 + BUILDS.index(build),
        n=N,
    )


def run(sim, meta):
    build = meta["build"]
    sample = x.m.sampler(sim, build, x.grid(build), json.loads(x.m.CACHE.read_text()))
    return dict(meta=meta, sample=sample(0, N, meta["seed"]))


def compare(row, model, reference):
    build = row["meta"]["build"]
    base = row["sample"]
    if (
        model["method"] != "model"
        or reference["method"] != "reference"
        or model["grid"] != x.grid(build)
        or reference["grid"] != model["grid"]
        or row["meta"] != setup(build)
        or base["n"] != N
        or base["seed"] != row["meta"]["seed"]
        or not 0 < base["dps"] < float("inf")
        or not 0 < base["se"] < float("inf")
    ):
        raise ValueError("Invalid baseline")
    a, b = model["scores"], reference["scores"]

    def error(dps):
        return 100 * mean(
            abs(a[k]["dps"] / a[0]["dps"] - b[k]["dps"] / dps) for k in a if k != 0
        )

    return b[0]["dps"], base["dps"], base["se"], error(b[0]["dps"]), error(base["dps"])


def contrasts(model, reference):
    """Mastery balances the fixed rating total and is not an independent axis."""
    if model["grid"] != reference["grid"] or any(
        sum(row[1:]) != 2400 for row in model["grid"]
    ):
        raise ValueError("Invalid rating budget")
    rows = {
        k: (level, crit, haste, vers)
        for k, (level, crit, haste, _, vers) in enumerate(model["grid"])
    }
    return {
        name: slot_gains(model, reference, rows, i)
        for i, name in enumerate(("bow", "crit", "haste", "vers"))
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        with ThreadPoolExecutor(len(BUILDS)) as pool:
            rows = list(pool.map(lambda b: run(sys.argv[1], setup(b)), BUILDS))
        OUTPUT.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
    for build, row in zip(BUILDS, json.loads(OUTPUT.read_text()), strict=True):
        if row["meta"]["build"] != build:
            raise ValueError("Out of order")
        model = x.load_screen(build, "model")
        reference = x.load_screen(build, "reference")
        print(build, *compare(row, model, reference))
        print(contrasts(model, reference))
