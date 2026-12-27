"""SimC controls for changes exposed by exhaustive affordable level-sum search."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from .fury90_cold import node
from .fury90_combat import control, line
from .fury90_inputs import quote
from .fury90_outfits import Outfit
from .fury90_pairs import comparisons
from .fury90_picker import ratios
from .fury90_screen import screen
from .fury_rank import score
from .fury_report import write

SEED = 719003


def candidates(root, exe):
    for row, base, old, new in comparisons(root, exe):
        if (row["highest_level_sum"], -row["lowest_cost_at_highest"]) <= (
            row["seed_level_sum"],
            -row["seed_cost"],
        ):
            continue
        if not old or not new:
            raise ValueError("unpaired market")
        yield row, tuple(Outfit(picks, quote(base, picks)[1]) for picks in (old, new))


def validate(plan, raw, receipt, index):
    if (
        receipt["receipt"] != sha256(raw).hexdigest()
        or receipt["index"] != index
        or receipt["levels"] != [p.level for p in plan.picks]
        or receipt["cost"] != plan.cost
    ):
        raise ValueError("unverified pair")


def audit(root, out, cases):
    path = out / "purchases.jsonl"
    plans = []
    with path.open("x") as f:
        for row, pair in cases:
            for plan in pair:
                plans.append(plan)
                print(json.dumps(plan.receipt((row["snapshot"], row["realm"]))), file=f)
    results = out / "receipts.jsonl"
    node("verify-auction-fury90", results, root / "m82/market", path)
    for i, (plan, raw, receipt) in enumerate(
        zip(
            plans,
            path.read_bytes().splitlines(),
            results.read_bytes().splitlines(),
            strict=True,
        )
    ):
        validate(plan, raw, json.loads(receipt), i)


def direct(out, jobs, exe, workers, n, *, seed=171301):
    raw, owned = control()
    actor = out / "actor.simc"
    actor.write_text(raw)
    inputs = {(): line(owned, {})}
    for key, plan in jobs.items():
        value = plan.inputs(owned)
        if value is not None:
            inputs[key] = value
    values = score(
        exe,
        actor,
        inputs.values(),
        n,
        workers,
        bloodlust=True,
        raid="combined,skyfury",
        provisions=True,
        seed=seed,
    )
    return dict(zip(inputs, values, strict=True))


def run(root, exe, rust, out, workers=6, n=100):
    start = perf_counter()
    out.mkdir(parents=True)
    cases = list(candidates(root, exe))
    jobs = {plan.commands: plan for _, pair in cases for plan in pair}
    print(len(cases), "pairs", len(jobs), "distinct commands", flush=True)
    audit(root, out, cases)
    checks = screen(root, out / "native", jobs, n, SEED, workers, balance=True)
    native = ratios(jobs, checks)
    predicted = direct(out, jobs, rust, workers, n)
    rows = []
    for row, (old, new) in cases:
        a, b = old.commands, new.commands
        rows.append(
            dict(
                **row,
                old_commands=sha256(json.dumps(a).encode()).hexdigest(),
                new_commands=sha256(json.dumps(b).encode()).hexdigest(),
                seed=SEED,
                n=n,
                old_se=checks[a]["se"],
                new_se=checks[b]["se"],
                old_simc=checks[a]["dps"],
                new_simc=checks[b]["dps"],
                equipped_simc=checks[()]["dps"],
                old_rust=predicted.get(a),
                new_rust=predicted.get(b),
                equipped_rust=predicted[()],
                delta_pp=100 * (native[b] - native[a])
            )
        )
    write(out / "pairs.csv", rows)
    keys = predicted.keys() - {()}
    print("seconds", perf_counter() - start)
    print(
        "direct",
        len(keys),
        "of",
        len(jobs),
        "mean abs DPS (%)",
        mean(abs(predicted[k] / checks[k]["dps"] - 1) * 100 for k in keys),
        "gain MAE (pp)",
        mean(abs(predicted[k] / predicted[()] - native[k]) * 100 for k in keys),
    )
    print(
        "higher DPS",
        sum(r["delta_pp"] > 0 for r in rows),
        "mean delta",
        mean(r["delta_pp"] for r in rows),
        "best new vs equipped (%)",
        100 * max(native[p[1].commands] - 1 for _, p in cases),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "exe", "rust", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--n", type=int, default=100)
    run(**vars(p.parse_args()))
