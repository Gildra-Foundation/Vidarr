"""M78. Independent reranking of distinct inputs and a common SimC final.

Use only the guarded screen to select and score the second pass. Read the
separate all-native screen after freezing every list of recommendations.
"""

import argparse
import json
from pathlib import Path
import time

from .fury_build import Native
from .fury_combinations import singletons
from .fury_comparison import verified
from .fury_confirm import run as confirm
from .fury_coverage import coverage
from .fury_guard import refine, route
from .fury_rank import SQUISH_ANSWERS
from .fury_report import write
from .fury_screen import offers
from .fury_slot_combat import build, profile
from .fury_union import evaluate
from .market_effects import digest

FINAL = 2000
SEED = 316157


def second_pass(root, exe, folder, workers):
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("wrong market allocations")
    rows = list(offers(root / "m49/catalog", root / "m62/staged/rust.jsonl"))
    model, fallback = route(
        rows, coverage(root, rows), build(root / "m60/coated.txt", answers)
    )
    actor = folder / "actor.simc"
    actor.write_text(profile())
    groups = singletons(root / "m77/guarded/rank.jsonl")
    return refine(root, exe, folder, workers, actor, groups, model, fallback)


def run(root, exe, output, workers):
    folder = root / "m78"
    folder.mkdir(exist_ok=False)
    start = time.monotonic()
    ranked = second_pass(root, exe, folder, workers)
    print("second_pass_s", time.monotonic() - start, flush=True)
    arms = {
        "guarded": verified(root / "m77/guarded")[0],
        "refined": ranked,
        "native": verified(root / "m76/bench/native")[0],
    }
    if any(set(group) != set(ranked) for group in arms.values()):
        raise ValueError("realm mismatch")
    jobs = [
        r["commands"]
        for groups in arms.values()
        for rows in groups.values()
        for r in rows[:5]
    ]
    confirm(root, folder, FINAL, workers, SEED, commands=jobs, version=Native.ENCHANTS)
    with (folder / "confirm.jsonl").open() as f:
        samples = list(map(json.loads, f))
    checks = {tuple(x["cmd"]): x for x in samples}
    if (
        set(checks) != {()} | set(map(tuple, jobs))
        or len(samples) != len(checks)
        or any((x["n"], x["seed"]) != (FINAL, SEED) for x in samples)
    ):
        raise ValueError("incomplete joint final")
    report = list(evaluate(arms, checks))
    write(output, report)
    for name in arms:
        group = [r for r in report if r["arm"] == name]
        print(
            name,
            sum(r["hit"] for r in group),
            "max_loss_pp",
            max(r["loss_pp"] for r in group),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
