"""Reconstruct the M98 run, then increase only its second-stage sample out of timer."""

import argparse
from pathlib import Path
from time import perf_counter

from .fury90_final_trace import decisions
from .fury90_joint_audit import digest, read, verify
from .fury90_joint_union import LONG_SEED, consistent
from .fury90_passive import Passive
from .fury90_picker import flatten, predict, ratios, shortlist
from .fury90_screen import confirm
from .fury_report import write


def compare(search, reference, current, observed):
    for scope, plans in search.groups.items():

        def best(keys):
            return min(
                [(), *keys],
                key=lambda k: (-observed[k]["dps"], plans[k].cost if k else 0, k),
            )

        old = search.finalists[scope]
        new = current[scope]
        previous = reference[scope]
        for k, price in previous.items():
            if plans[k].cost != price:
                raise ValueError("unmatched prior price")
        union = old.keys() | new.keys() | previous.keys()
        optimum = best(union)
        prior = best(old.keys() | previous.keys())

        def loss(rows):
            return (
                100
                * (observed[optimum]["dps"] - observed[best(rows)]["dps"])
                / observed[()]["dps"]
            )

        yield dict(
            snapshot=scope[0],
            realm=scope[1],
            combined=len(union),
            prior_in_200=int(prior in old or not prior),
            prior_in_1000=int(prior in new or not prior),
            best_in_200=int(optimum in old or not optimum),
            best_in_1000=int(optimum in new or not optimum),
            loss_200_pp=loss(old),
            loss_1000_pp=loss(new),
            changed=len(new.keys() - old.keys()),
            gain_pp=100 * (observed[optimum]["dps"] / observed[()]["dps"] - 1),
            winner_copper=plans[optimum].cost if optimum else 0,
        )


def run(root, union, out, pairs, rust, workers=6):
    out.mkdir()
    folder = root / "m98"
    search = verify(root, "m98", pairs, True, passive=True)
    for name in ("choices.jsonl", "final/scores.jsonl"):
        if digest(folder / "picker" / name) != digest(
            root / "m90-hybrid/picker" / name
        ):
            raise ValueError("previous finalists or native confirmation changed")
    write(out / "times.csv", [search.times])
    print("verified", search.times, flush=True)
    jobs = flatten(search.refined)
    policy = Passive(folder)
    t = perf_counter()
    values = predict(folder, out / "refine", jobs, rust, workers, 1000, passive=policy)
    top = shortlist(search.refined, values, 5)
    print("refined", len(jobs), perf_counter() - t, flush=True)
    # Never use the earlier native results to rank the new proposals.
    selected = flatten(top)
    reference = decisions(root / "m90-reference/picker")
    observed = read(union / "long/scores.jsonl", 2000, LONG_SEED)
    added = {k: v for k, v in selected.items() if k not in observed}
    print("additional native checks plus equipped", len(added), flush=True)
    fresh = confirm(root, out / "extra", added, 2000, LONG_SEED, workers, overlap=True)
    consistent(observed, fresh)
    observed.update(fresh)
    all_tests = {**flatten(search.finalists), **selected}
    for scope, previous in reference.items():
        all_tests.update({k: search.groups[scope][k] for k in previous})
    ratios(all_tests, {k: observed[k] for k in [(), *all_tests]})
    write(out / "refine.csv", list(compare(search, reference, top, observed)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "union", "out", "pairs", "rust"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
