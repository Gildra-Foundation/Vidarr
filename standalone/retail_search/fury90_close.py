"""Resample close calls on a second native seed, independently of the picker."""

import argparse
from pathlib import Path
from .fury90_audit import read_scores
from .fury90_results import choices, code, gain, offers
from .fury90_screen import confirm
from .fury_report import write

MARGIN = 0.2
N = 6000
SEED = 824771


def select(rows, long, h, r):
    checked = (rows.keys() & long.keys()) | {()}
    best = max(gain(long[k]) for k in checked)
    challengers = {k for k in checked if gain(long[k]) >= best - MARGIN}
    for path in (h, r):
        (picked,) = [k for k, v in path.items() if v["selected"]]
        if picked not in checked:
            raise ValueError("unverified old choice")
        challengers.add(picked)
    return challengers | {()}


def run(root, folder, docs, workers):
    g = offers(folder / "hybrid/offers.jsonl")
    h = choices(folder / "hybrid", g)
    r = choices(folder / "reference", g)
    long = read_scores(folder / "audit/long/scores.jsonl")
    groups = {
        scope: select(rows, long, h[scope], r[scope]) for scope, rows in g.items()
    }
    keys = sorted(set.union(*groups.values()) - {()})
    print("second seed", len(keys), flush=True)
    scores = confirm(root, folder / "close", keys, N, SEED, workers)
    if scores.keys() != set(keys) | {()}:
        raise ValueError("incomplete second seed")
    results = []
    for scope, plans in groups.items():

        def price(k):
            return g[scope][k]["total"] if k else 0

        def leader(sample):
            return min(plans, key=lambda k: (-gain(sample[k]), price(k), k))

        ordered = sorted(plans, key=lambda k: (-gain(scores[k]), price(k), k))
        for rank, k in enumerate(ordered, 1):
            if scores[k]["levels"] != long[k]["levels"]:
                raise ValueError("gear changed")
            results.append(
                dict(
                    snapshot=scope[0],
                    realm=scope[1],
                    rank=rank,
                    id=code(k),
                    cost=price(k),
                    hybrid_rank=h[scope].get(k, {}).get("rank", ""),
                    reference_rank=r[scope].get(k, {}).get("rank", ""),
                    selected_hybrid=int(h[scope].get(k, {}).get("selected", False)),
                    selected_reference=int(r[scope].get(k, {}).get("selected", False)),
                    best_2000=int(k == leader(long)),
                    gain_2000_pct=round(gain(long[k]), 6),
                    gain_6000_pct=round(gain(scores[k]), 6),
                    dps=round(scores[k]["dps"], 4),
                    se=round(scores[k]["se"], 4),
                    loss_pp=round(gain(scores[ordered[0]]) - gain(scores[k]), 6),
                )
            )
    write(docs / "fury90-close-m82.csv", results)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "docs"):
        p.add_argument(name, type=Path)
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
