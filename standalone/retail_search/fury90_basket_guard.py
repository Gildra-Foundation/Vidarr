"""Optional additional SimC check for retained jewelry after a joint search.

This check never consumes DPS estimates from either M96 or M100. The original
five remain eligible and the equipped character competes on the same seed.
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

from .fury90_basket_check import COUNT, audit
from .fury90_basket_rank import propose, response
from .fury90_final_trace import decisions
from .fury90_gems import pool, quote
from .fury90_outfits import Outfit
from .fury90_picker import FINAL_SEED, emit, flatten, ratios, record
from .fury90_screen import confirm
from .fury_report import write


def extend(market, weights):
    picker = market / "picker"
    finalists = decisions(picker)
    groups = {scope: {} for scope in finalists}
    for path in ("offers.jsonl", "additional.jsonl"):
        with (picker / path).open() as stream:
            for r in map(json.loads, stream):
                scope = r["snapshot"], r["realm"]
                key = tuple(r["commands"])
                if key not in finalists[scope]:
                    continue
                if r["parts"] or not r["enhancements"] or key in groups[scope]:
                    raise ValueError(
                        "this additional check requires a jewelry-only final"
                    )
                offers = pool(market, scope[0])
                choice = quote([offers[tuple(v)] for v in r["enhancements"]])
                plan = Outfit((), (), choice)
                if plan.commands != key or plan.cost != finalists[scope][key]:
                    raise ValueError("unverified prior finalist")
                groups[scope][key] = plan
    added = {}
    for s, plans in groups.items():
        if plans.keys() != finalists[s].keys():
            raise ValueError("incomplete original five")
        if s[0] not in added:
            added[s[0]] = [
                Outfit((), (), choice)
                for _, choice in propose(market, s[0], weights, COUNT)
            ]
        for p in added[s[0]]:
            plans.setdefault(p.commands, p)
    return groups, finalists


def winner(plans, scores):
    return min(
        [(), *plans], key=lambda k: (-scores[k]["dps"], plans[k].cost if k else 0, k)
    )


def run(root, market, out, rust, workers=6):
    out.mkdir()
    t = perf_counter()
    axes = list(response(out, rust, workers))
    write(out / "axes.csv", axes)
    groups, original = extend(market, tuple(r["milli_dps"] for r in axes))
    audit(market, out, groups)
    jobs = flatten(groups)
    mid = perf_counter()
    print("verified", len(jobs), mid - t, flush=True)
    scores = confirm(root, out / "native", jobs, 750, FINAL_SEED, workers, overlap=True)
    ratios(jobs, scores)
    with (out / "guard.jsonl").open("x") as stream:
        for scope, plans in groups.items():
            first = winner({k: plans[k] for k in original[scope]}, scores)
            choice = winner(plans, scores)
            for k, plan in [((), Outfit((), ())), *plans.items()]:
                emit(
                    stream,
                    dict(
                        **record(scope, k, plan),
                        original=k in original[scope],
                        previous=k == first,
                        selected=k == choice,
                        **scores[k]
                    ),
                )
    elapsed = perf_counter() - t
    timings = dict(
        receipts=sum(map(len, groups.values())),
        commands=len(jobs),
        workers=workers,
        prepare_s=mid - t,
        full_s=elapsed,
    )
    (out / "guard.json").write_text(json.dumps(timings, indent=2) + "\n")
    print(timings, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "market", "out", "rust"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
