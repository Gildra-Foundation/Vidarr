"""Resample close finalists, keeping the baseline eligible outside the five."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import json
from pathlib import Path
import math
import time
from .market_finalists import plans, OPTIONS
from .market_thresholds import BUILD, proof, cached
from .market_set_combat import measure
from .market_effects import digest

REPEAT = dict(iterations=2000, seed=154747)


def contenders(tokens, values, margin):
    if not math.isfinite(margin) or margin < 0 or not tokens:
        raise ValueError("invalid margin or empty group")
    if any(not 0 < values[t] < math.inf for t in tokens):
        raise ValueError("invalid DPS")
    best = max(values[t] for t in tokens)
    return [
        i
        for i, t in enumerate(tokens)
        if 100 * (best - values[t]) <= margin * values[tokens[0]]
    ]


def choose(indices, tokens, prices, values):
    return min(indices, key=lambda i: (-values[tokens[i]], prices[i], i))


def run(
    binary, folder, actors, selected, original, cache, report, margin=1.0, workers=2
):
    if digest(binary) != BUILD or REPEAT["seed"] == OPTIONS["seed"]:
        raise ValueError("invalid repeat")
    start = time.monotonic()
    jobs, links, rows = plans(folder, actors, selected)
    initial = {t: cached(original / (t + ".json"), t) for t in jobs}
    requested = set()
    groups = {}
    for key, (base, candidates) in links.items():
        tokens = [base, *candidates]
        prices = [0, *(r["total"] for r in rows[key])]
        near = contenders(tokens, initial, margin)
        groups[key] = tokens, prices, near
        if len(near) > 1:
            requested.update(tokens[i] for i in near)
    cache.mkdir(exist_ok=True)

    def repeat(t):
        job = jobs[t]
        token = proof(dict(job, **REPEAT))
        path = cache / (token + ".json")
        if not path.exists():
            dps = measure(binary, actors, job, **REPEAT)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(proof=token, dps=dps)))
            tmp.replace(path)
        return cached(path, token)

    print(
        "repeat",
        len(requested),
        "groups",
        sum(len(g[2]) > 1 for g in groups.values()),
        flush=True,
    )
    fresh = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = {pool.submit(repeat, t): t for t in sorted(requested)}
        for n, f in enumerate(as_completed(tasks), 1):
            fresh[tasks[f]] = f.result()
            if n % 10 == 0 or n == len(tasks):
                print(n, round(time.monotonic() - start, 2), flush=True)
    pooled = {
        t: (initial[t] * OPTIONS["iterations"] + d * REPEAT["iterations"])
        / (OPTIONS["iterations"] + REPEAT["iterations"])
        for t, d in fresh.items()
    }
    with report.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "profile realm contenders original_rank repeat_rank pooled_rank original_cost pooled_cost pooled_delta_pp".split()
        )
        for key, (tokens, prices, near) in sorted(groups.items()):
            old = choose(near, tokens, prices, initial)
            if len(near) == 1:
                new = combined = old
                delta = 0.0
            else:
                new = choose(near, tokens, prices, fresh)
                combined = choose(near, tokens, prices, pooled)
                delta = (
                    100
                    * (pooled[tokens[combined]] - pooled[tokens[old]])
                    / initial[tokens[0]]
                )
            writer.writerow(
                [
                    *key,
                    "/".join(map(str, near)),
                    old,
                    new,
                    combined,
                    prices[old],
                    prices[combined],
                    delta,
                ]
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in (
        "binary",
        "folder",
        "actors",
        "selected",
        "original",
        "cache",
        "report",
    ):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--margin", type=float, default=1.0)
    p.add_argument("--workers", type=int, default=2)
    run(**vars(p.parse_args()))
