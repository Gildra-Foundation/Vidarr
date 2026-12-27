"""Audit the direct formula path against independent M90 and M100 controls."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean

from .fury90_basket_repeat import load, SEED
from .fury90_combat import control, line
from .fury90_expected import evaluate
from .fury90_inputs import inventory
from .fury90_joint_audit import read, verify
from .fury90_joint_union import LONG_SEED, gain
from .fury90_mixed_report import serial, timing
from .fury90_passive_report import restore
from .fury90_picker import flatten, ratios
from .fury_report import write

NAME = "m107-formula"


def old_controls(root):
    """Match the 48 original purchase commands, including deep changes."""
    scores = read(root / "m90/union/long/scores.jsonl", 2000, LONG_SEED)
    plans = {}
    for branch in ("m90-reference", "m90-hybrid"):
        market = root / branch
        scopes = {
            s: (base, {(p.slot, p.key): p for p in variants})
            for s, base, variants in inventory(market)
        }
        for file in ("offers.jsonl", "additional.jsonl"):
            with (market / "picker" / file).open() as stream:
                for row in map(json.loads, stream):
                    key = tuple(row["commands"])
                    if key in scores and key not in plans:
                        plans[key] = restore(market, scopes, row)
    ratios(plans, scores)
    return plans, {k: v["dps"] for k, v in scores.items()}


def basket_controls(root):
    groups, _, a = load(root, root / "m96-baskets")
    b = read(root / "m100-repeat/native/scores.jsonl", 2000, SEED)
    ratios(flatten(groups), b)
    return groups, {k: (a[k]["dps"] + b[k]["dps"]) / 2 for k in a}


def forecast(exe, out, jobs):
    raw, owned = control()
    actor = out / "actor.simc"
    actor.write_text(raw)
    inputs = {(): line(owned, {})}
    for key, plan in jobs.items():
        row = plan.inputs(owned)
        if row is not None:
            inputs[key] = row
    return dict(zip(inputs, evaluate(exe, actor, inputs.values()), strict=True))


def accuracy(group, plans, truth, predicted):
    for k, p in plans.items():
        row = dict(
            sample=group,
            command=serial(k),
            depth=len(p.picks),
            simc=truth[k],
            simc_gain_pp=gain(truth[k], truth[()]),
            expected="",
            error_pct="",
            gain_error_pp="",
        )
        if k in predicted:
            row.update(
                expected=predicted[k],
                error_pct=gain(predicted[k], truth[k]),
                gain_error_pp=gain(predicted[k], predicted[()]) - row["simc_gain_pp"],
            )
        yield row


def decision(scope, pool, truth, shortlist, chosen, ranked):
    def rank(k):
        return -truth[k], pool[k].cost if k else 0, k

    best = min([(), *pool], key=rank)
    known = pool.keys() | {()}

    def loss(k):
        return 100 * (truth[best] - truth[k]) / truth[()] if k in known else ""

    picks = shortlist.keys() | {()}
    return dict(
        snapshot=scope[0],
        realm=scope[1],
        controlled=len(pool),
        winner=serial(best),
        winner_offered=int(not best or best in ranked),
        winner_in_five=int(best in picks),
        winner_chosen=int(best == chosen),
        known_picks=len(picks & known) - 1,
        shortlist_loss_pp=loss(min(picks, key=rank)) if picks <= known else "",
        chosen_loss_pp=loss(chosen),
        chosen=serial(chosen),
    )


def run(root, out, exe, pairs):
    out.mkdir(exist_ok=True, parents=True)
    old, truth = old_controls(root)
    groups, combined = basket_controls(root)
    jobs = flatten(groups)
    predicted = forecast(exe, out, old | jobs)
    rows = []
    for group, plans, control_dps in [("M90", old, truth), ("M100", jobs, combined)]:
        batch = list(accuracy(group, plans, control_dps, predicted))
        tested = [r for r in batch if r["expected"] != ""]
        print(
            group,
            len(tested),
            len(batch),
            *[mean(abs(r[k]) for r in tested) for k in ("error_pct", "gain_error_pp")],
            flush=True
        )
        rows.extend(batch)
    write(out / "errors.csv", rows)
    result = verify(
        root, NAME, pairs, True, passive=True, mixed=True, hunt=True, formula=exe
    )
    if any(v["dps"] != predicted[k] for k, v in result.rust.items() if k in predicted):
        raise ValueError("standalone formula differs from ranking")
    print(timing(result), flush=True)
    write(out / "timing.csv", [timing(result)])
    markets = [
        decision(
            s, g, combined, result.finalists[s], result.winners[s], result.groups[s]
        )
        for s, g in groups.items()
    ]
    print(
        Counter(
            tuple(
                r[k]
                for k in (
                    "winner_offered",
                    "winner_in_five",
                    "winner_chosen",
                    "known_picks",
                )
            )
            for r in markets
        )
    )
    write(out / "markets.csv", markets)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out", "exe", "pairs"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
