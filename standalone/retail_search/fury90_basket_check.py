"""Independent challenge to the jewelry shortlist, outside both M90 timings."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from .fury90_basket_rank import propose, response
from .fury90_cold import node
from .fury90_inputs import markets
from .fury90_outfits import Outfit, jewelry
from .fury90_pair_check import direct
from .fury90_picker import emit, flatten, ratios, record, shortlist
from .fury90_screen import confirm
from .fury_report import write

COUNT = 12


def pool(root, weights):
    groups, recipes, scores = {}, {}, {}
    for r in markets(root):
        s = r["snapshot"]
        if s not in recipes:
            # Include every older multi-good basket. Single host choices were
            # screened in both M90 paths and none made their final lists.
            original = {
                v.commands: v for v in jewelry(root, s) if len(v.enhancements.parts) > 1
            }
            added = {}
            for rank, (value, choice) in enumerate(propose(root, s, weights, COUNT), 1):
                plan = Outfit((), (), choice)
                added[plan.commands] = plan
                scores[s, plan.commands] = (rank, value)
            if len(added) != COUNT:
                raise ValueError("short proposal list")
            recipes[s] = original | added
        groups[s, r["realm"]] = recipes[s]
    if len(groups) != 12:
        raise ValueError("incomplete coverage")
    return groups, scores


def audit(root, out, groups):
    raw = out / "proposed.jsonl"
    with raw.open("x") as stream:
        for scope, plans in groups.items():
            for key, plan in plans.items():
                emit(stream, record(scope, key, plan))
    answers = out / "checked.jsonl"
    node("verify-auction-fury90-baskets", answers, root / "m82", raw)
    for i, (line, check) in enumerate(
        zip(
            raw.read_bytes().splitlines(),
            answers.read_bytes().splitlines(),
            strict=True,
        )
    ):
        if json.loads(check) != dict(
            index=i, receipt=sha256(line).hexdigest(), total=json.loads(line)["total"]
        ):
            raise ValueError("different basket after independent replay")


def previous(root, groups, mode):
    path = root / mode / "picker/choices.jsonl"
    finalists = {scope: {} for scope in groups}
    for r in map(json.loads, path.read_bytes().splitlines()):
        scope = r["snapshot"], r["realm"]
        if not r["rank"]:
            continue
        key = tuple(r["commands"])
        if groups[scope][key].cost != r["total"]:
            raise ValueError("different control prices")
        finalists[scope][key] = r["rank"]
    if any(len(v) != 5 for v in finalists.values()):
        raise ValueError("incomplete prior finalists")
    return finalists


def run(root, out, rust, workers=4):
    start = perf_counter()
    out.mkdir()
    market = root / "m90-hybrid"
    axes = list(response(out, rust, workers))
    write(out / "axes.csv", axes)
    groups, scores = pool(market, tuple(r["milli_dps"] for r in axes))
    jobs = flatten(groups)
    print("proposed", len(jobs), perf_counter() - start, flush=True)
    audit(market, out, groups)
    before = previous(root, groups, "m90-hybrid")
    native = previous(root, groups, "m90-reference")
    predicted = direct(out, jobs, rust, workers, 500, seed=109123)
    top = shortlist(groups, predicted, 5)
    print(
        "confirmed receipts, starting full SimC check",
        perf_counter() - start,
        flush=True,
    )
    observed = confirm(root, out / "native", jobs, 2000, 478171, workers, overlap=True)
    gains = ratios(jobs, observed)
    rows = []
    for scope, plans in groups.items():

        def best(keys):
            return min(
                [(), *keys],
                key=lambda k: (-gains.get(k, 1), plans[k].cost if k else 0, k),
            )

        optimum = best(plans)
        for k, plan in plans.items():
            rank, value = scores.get((scope[0], k), ("", ""))
            rows.append(
                dict(
                    snapshot=scope[0],
                    realm=scope[1],
                    cost=plan.cost,
                    proposal_rank=rank,
                    score=value,
                    hybrid_rank=before[scope].get(k, ""),
                    native_rank=native[scope].get(k, ""),
                    new_rank=list(top[scope]).index(k) + 1 if k in top[scope] else "",
                    long_best=int(k == optimum),
                    in_old_hybrid=int(k == best(before[scope])),
                    in_old_native=int(k == best(native[scope])),
                    in_new=int(k == best(top[scope])),
                    simc_dps=observed[k]["dps"],
                    simc_se=observed[k]["se"],
                    simc_pp=100 * (gains[k] - 1),
                    rust_pp=100 * (predicted[k] / predicted[()] - 1),
                    parts=json.dumps(plan.enhancements.parts, separators=(",", ":")),
                )
            )
    write(out / "baskets.csv", rows)
    print(
        "done",
        len(rows),
        observed[()]["dps"],
        predicted[()],
        perf_counter() - start,
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out", "rust"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=4)
    run(**vars(p.parse_args()))
