"""One fixed-budget holdout across the union of both SimC shortlists."""

from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from math import comb, sqrt
from statistics import mean, stdev
from time import perf_counter
import sys
import paired_search as p
from retail_search.paired import critical

BLOCKS = 24
SIZE = 500


def layout(build):
    reference, old, new = (p.replay(build, mode) for mode in p.METHODS)
    if old["final"]["shortlist"] != new["final"]["shortlist"]:
        raise ValueError("Mismatched model shortlists")
    keys = sorted(set(reference["final"]["shortlist"]) | set(new["final"]["shortlist"]))
    return dict(
        keys=keys,
        grid=p.grid(build),
        talents=p.m.BUILDS[build],
        bows=json.loads(p.m.CACHE.read_text()),
        seed=p.seed(build, "paired") + 10000,
        n=SIZE,
    )


def run(sim, meta):
    build = next(b for b in p.m.BUILDS if p.m.BUILDS[b] == meta["talents"])
    sample = p.m.sampler(sim, build, meta["grid"], meta["bows"])

    def job(args):
        i, k = args
        row = sample(k, SIZE, meta["seed"] + i)
        if (row["seed"], row["n"]) != (meta["seed"] + i, SIZE):
            raise ValueError("Invalid SimC holdout")
        return row["dps"]

    start = perf_counter()
    keys = meta["keys"]
    with ThreadPoolExecutor(5) as pool:
        values = list(pool.map(job, ((i, k) for i in range(BLOCKS) for k in keys)))
    return dict(
        meta=meta,
        seconds=perf_counter() - start,
        blocks=[values[i : i + len(keys)] for i in range(0, len(values), len(keys))],
    )


def report(meta, data):
    if data["meta"] != meta or not 0 < data["seconds"] < float("inf"):
        raise ValueError("Invalid layout")
    blocks = data["blocks"]
    if len(blocks) != BLOCKS or any(
        len(row) != len(meta["keys"]) or not all(0 < x < float("inf") for x in row)
        for row in blocks
    ):
        raise ValueError("Invalid holdout")
    samples = dict(zip(meta["keys"], zip(*blocks, strict=True), strict=True))
    t = critical(BLOCKS - 1, comb(len(samples), 2))
    bounds = {k: [0.0, 0.0] for k in samples}
    for a, b in combinations(samples, 2):
        gaps = [x - y for x, y in zip(samples[a], samples[b], strict=True)]
        delta = mean(gaps)
        margin = t * stdev(gaps) / sqrt(BLOCKS)
        if margin == 0:
            raise ValueError("Degenerate pair")
        for key, diff in ((a, -delta), (b, delta)):
            bounds[key] = [
                max(bounds[key][0], diff - margin),
                max(bounds[key][1], diff + margin),
            ]
    return {k: (mean(samples[k]), *bounds[k]) for k in samples}


if __name__ == "__main__":
    for build in p.BASES:
        meta = layout(build)
        output = p.path(build, "confirm")
        if len(sys.argv) > 1:
            data = run(sys.argv[1], meta)
            report(meta, data)
            output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        data = json.loads(output.read_text())
        print(build, data["seconds"], report(meta, data), flush=True)
