"""Count M95 optional routes on the frozen M90 first and joint screens only."""

import argparse
from collections import Counter
import csv
from pathlib import Path

from .fury90_audit import OFFERS
from .fury90_combat import control
from .fury90_gems import pool, quote
from .fury90_inputs import inventory, verified
from .fury90_outfits import Outfit
from .fury90_passive import Passive

STAGES = (
    (
        "first",
        "offers",
        OFFERS,
        "50726f69ce77bab01d4d88337d53f10d06f6dd104401322f9b422a598874926f",
    ),
    (
        "joint",
        "additional",
        "3966954cda957fc6dc1ec2ace1670d0340eab60a612bc8abd84d0482272c9d4c",
        "c0ea66d2d71cba1fffd38de387d78a7f386fcecb20d6e51d7d78e0cd303a6bfc",
    ),
)


def restore(root, scopes, row):
    scope = row["snapshot"], row["realm"]
    base, offers = scopes[scope]
    parts = tuple(map(tuple, row["parts"]))
    picks = tuple(offers[slot, key] for slot, key, *_ in parts)
    improvements = None
    if row["enhancements"]:
        stock = pool(root, scope[0])
        improvements = quote(
            [stock[tuple(key)] for key in row["enhancements"]],
            [p.slot for p in picks],
            row["cost"],
        )
    plan = Outfit(picks, parts, improvements)
    if (
        plan.commands != tuple(row["commands"])
        or plan.cost != row["total"]
        or plan.receipt(scope)["cost"] != row["cost"]
    ):
        raise ValueError("unmatched receipt")
    plan.verify(root, scope, base)
    return plan


def report(root):
    _, owned = control()
    policy = Passive(root)
    scopes = {
        scope: (base, {(p.slot, p.key): p for p in offers})
        for scope, base, offers in inventory(root)
    }
    seen = set()
    picker = root / "picker"
    for stage, name, proposals, scores in STAGES:
        native = {
            tuple(r["commands"])
            for r in verified(picker / stage / "fallback/scores.jsonl", scores)
        } - {()}
        jobs = {}
        for row in verified(picker / f"{name}.jsonl", proposals):
            key = tuple(row["commands"])
            if key in seen:
                continue
            plan = restore(root, scopes, row)
            if (key in native) != any(p.item is None for p in plan.picks):
                raise ValueError("unexpected M90 route")
            seen.add(key)
            if key in native:
                jobs[key] = plan
        if jobs.keys() != native:
            raise ValueError("missing original native commands")
        counts = Counter()
        for key, plan in jobs.items():
            resolved, reasons = policy.inspect(plan, owned)
            if reasons:
                label = "fallback"
            else:
                if (
                    resolved.commands != key
                    or resolved.cost != plan.cost
                    or resolved.inputs(owned) is None
                ):
                    raise ValueError("changed physical commands or unresolved combat")
                kinds = {policy.source(p) for p in plan.picks if p.item is None}
                label = "+".join(sorted(kinds))
            counts[label, "all"] += 1
            if len(plan.picks) > 1:
                counts[label, "joint"] += 1
            if plan.enhancements:
                counts[label, "improved"] += 1
        for label in sorted({k for k, _ in counts}):
            yield (
                stage,
                label,
                counts[label, "all"],
                counts[label, "joint"],
                counts[label, "improved"],
            )
    if len(seen) != 20372:
        raise ValueError("wrong M90 command count")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("csv", type=Path)
    options = parser.parse_args()
    rows = list(report(options.root))
    with options.csv.open("x") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            ("stage", "source", "commands", "multiple_equipment", "with_enhancements")
        )
        writer.writerows(rows)
