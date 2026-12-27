"""Audit the fixed M101 decision on M96 and M100, never selecting on their outcomes."""

import argparse
import json
from pathlib import Path

from .fury90_basket_guard import winner
from .fury90_basket_repeat import SEED, load
from .fury90_joint_audit import read
from .fury90_picker import FINAL_SEED, flatten, ratios
from .fury_report import write


def results(plans, subset, previous, live, a, b):
    joint = {k: dict(dps=(a[k]["dps"] + b[k]["dps"]) / 2) for k in [(), *plans]}
    chosen = winner(subset, live)
    prior = winner(previous, live)
    for name, scores in (("initial", a), ("repeat", b), ("combined", joint)):
        best = winner(plans, scores)

        def delta(k):
            return 100 * (scores[best]["dps"] - scores[k]["dps"]) / scores[()]["dps"]

        yield dict(
            sample=name,
            candidates=len(subset),
            hit=int(best in subset or not best),
            selected_best=int(best == chosen),
            changed=int(prior != chosen),
            shortlist_loss_pp=delta(winner(subset, scores)),
            chosen_loss_pp=delta(chosen),
            original_loss_pp=delta(prior),
            price=plans[chosen].cost if chosen else 0,
            original_price=plans[prior].cost if prior else 0,
            selected=json.dumps(chosen, separators=(",", ":")),
        )


def run(root, market, folder, repeat, guard, output):
    groups, _, a = load(root, folder)
    b = read(repeat / "native/scores.jsonl", 2000, SEED)
    ratios(flatten(groups), b)
    live = read(guard / "native/scores.jsonl", 750, FINAL_SEED)
    before = read(market / "picker/final/scores.jsonl", 750, FINAL_SEED)
    if any(live.get(k) != v for k, v in before.items()):
        raise ValueError("the original top-five outcomes changed")
    by_scope = {s: {} for s in groups}
    for r in map(json.loads, (guard / "guard.jsonl").read_bytes().splitlines()):
        scope = r["snapshot"], r["realm"]
        k = tuple(r["commands"])
        if (
            k in by_scope[scope]
            or r["dps"] != live[k]["dps"]
            or r["total"] != (groups[scope][k].cost if k else 0)
        ):
            raise ValueError("invalid recorded decision")
        by_scope[scope][k] = r
    rows = []
    for scope, data in by_scope.items():
        plans = groups[scope]
        subset = {k: plans[k] for k in data if k}
        previous = {k: plans[k] for k in data if data[k]["original"]}
        if len(previous) != 5 or () not in data:
            raise ValueError("missing prior choice or equipped")
        for field, items in (("selected", subset), ("previous", previous)):
            if [k for k in data if data[k][field]] != [winner(items, live)]:
                raise ValueError("invalid choice")
        for row in results(plans, subset, previous, live, a, b):
            rows.append(dict(snapshot=scope[0], realm=scope[1], **row))
    write(output, rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "market", "folder", "repeat", "guard", "output"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
