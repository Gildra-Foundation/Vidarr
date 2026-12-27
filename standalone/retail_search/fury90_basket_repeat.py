"""Measure shortlist stability on a second independent SimC sample of all M96 baskets."""

import argparse
import csv
import json
from hashlib import sha256
from pathlib import Path

from .fury90_basket_check import pool
from .fury90_joint_audit import read
from .fury90_picker import flatten, ratios, record
from .fury90_screen import confirm
from .fury_report import write

SEED = 661921


def load(root, folder):
    with (folder / "axes.csv").open() as stream:
        weights = tuple(int(r["milli_dps"]) for r in csv.DictReader(stream))
    groups, _ = pool(root / "m90-hybrid", weights)
    jobs = flatten(groups)
    original = read(folder / "native/scores.jsonl", 2000, 478171)
    ratios(jobs, original)
    offers = (folder / "proposed.jsonl").read_bytes().splitlines()
    checks = (folder / "checked.jsonl").read_bytes().splitlines()
    scores = {}
    with (folder / "baskets.csv").open() as stream:
        for i, (raw, check, row) in enumerate(
            zip(offers, checks, csv.DictReader(stream), strict=True)
        ):
            scope = row["snapshot"], int(row["realm"])
            proposal = json.loads(raw)
            k = tuple(proposal["commands"])
            plan = groups[scope][k]
            if (
                json.loads(check)
                != dict(index=i, receipt=sha256(raw).hexdigest(), total=plan.cost)
                or proposal != json.loads(json.dumps(record(scope, k, plan)))
                or row["parts"]
                != json.dumps(plan.enhancements.parts, separators=(",", ":"))
                or int(row["cost"]) != plan.cost
                or float(row["simc_dps"]) != original[k]["dps"]
                or (scope, k) in scores
            ):
                raise ValueError("unverified original basket")
            scores[scope, k] = row
    if len(scores) != sum(map(len, groups.values())):
        raise ValueError("missing prior purchases")
    return groups, scores, original


def report(groups, ranks, a, b):
    for scope, plans in groups.items():

        def best(keys, score):
            return min(
                [(), *keys], key=lambda k: (-score(k), plans[k].cost if k else 0, k)
            )

        def old(k):
            return a[k]["dps"]

        def new(k):
            return b[k]["dps"]

        def both(k):
            return (old(k) + new(k)) / 2

        for model in ("hybrid", "native", "new"):
            subset = {k for k in plans if ranks[scope, k][model + "_rank"]}
            if len(subset) != 5:
                raise ValueError("expected five prior finalists")
            for sample, metric in (
                ("initial", old),
                ("repeat", new),
                ("combined", both),
            ):
                leader = best(plans, metric)
                winner = best(subset, metric)
                original = best(plans, old)
                deployed = best(subset, old)
                yield dict(
                    snapshot=scope[0],
                    realm=scope[1],
                    method=model,
                    sample=sample,
                    n=len(plans),
                    hit=int(winner == leader),
                    unchanged=int(leader == original),
                    best_pp=100 * (metric(leader) / metric(()) - 1),
                    loss_pp=100 * (metric(leader) - metric(winner)) / metric(()),
                    first_choice_loss_pp=100
                    * (metric(leader) - metric(deployed))
                    / metric(()),
                    leader_copper=plans[leader].cost if leader else 0,
                    selected_copper=plans[winner].cost if winner else 0,
                    best_commands=json.dumps(leader, separators=(",", ":")),
                )


def run(root, folder, out, workers=6):
    out.mkdir()
    groups, ranks, first = load(root, folder)
    jobs = flatten(groups)
    print("verified", len(jobs), flush=True)
    second = confirm(root, out / "native", jobs, 2000, SEED, workers, overlap=True)
    ratios(jobs, second)
    write(out / "repeat.csv", list(report(groups, ranks, first, second)))
    print("done", second[()]["dps"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
