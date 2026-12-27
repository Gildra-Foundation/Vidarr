"""M78. Independent reranking of distinct inputs and a common SimC final.

Use only the guarded screen to select and score the second pass. Read the
separate all-native screen after freezing every list of recommendations.
"""

import argparse
import json
from pathlib import Path
import time

from .fury_build import Native
from .fury_combinations import order, singletons
from .fury_comparison import verified
from .fury_confirm import run as confirm
from .fury_coverage import coverage
from .fury_guard import merge, route
from .fury_rank import score, SQUISH_ANSWERS
from .fury_report import write
from .fury_screen import offers, run as screen
from .fury_slot_combat import build, profile
from .fury_union import evaluate
from .fury_verify import results
from .market_effects import digest

BREADTH = 16
DEPTH = 200
FINAL = 2000
SEED = 316157


def distinct(rows, model, fallback, breadth):
    # Among identical model inputs the first row is the cheapest one,
    # since ranking sorts by score then price. Keep native variants apart.
    seen = set()
    chosen = []
    for r in rows:
        (cmd,) = r["commands"]
        key = ("native", cmd) if cmd in fallback else ("rust", model[cmd])
        if key in seen:
            continue
        seen.add(key)
        chosen.append(r)
        if len(chosen) == breadth:
            break
    if len(chosen) != breadth or breadth < 5:
        raise ValueError("insufficient distinct controls")
    return chosen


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
    selected = {
        realm: distinct(group, model, fallback, BREADTH)
        for realm, group in groups.items()
    }
    keys = dict.fromkeys(r["commands"][0] for group in selected.values() for r in group)
    chosen = {"": model[""]} | {cmd: model[cmd] for cmd in keys if cmd in model}
    extra = {cmd: fallback[cmd] for cmd in keys if cmd in fallback}
    print(
        "commands",
        len(chosen) - 1,
        "lines",
        len(set(chosen.values())),
        "fallback",
        len(extra),
        flush=True,
    )
    dps = score(
        exe,
        actor,
        list(chosen.values()),
        DEPTH,
        workers,
        bloodlust=True,
        raid="combined,skyfury",
        provisions=True,
    )
    checks = {}
    if extra:
        screen(
            Native.ENCHANTS.executable(root),
            root / "m52/actors/fury-warrior",
            folder / "fallback",
            ([cmd] for cmd in extra),
            DEPTH,
            207121,
            workers,
            version=Native.ENCHANTS,
        )
        checks = results(folder / "fallback")
    values = merge(chosen, dps, extra, checks)

    def rerank(row):
        dps, base = values[row["commands"][0]]
        return dict(row, ratio=dps / base)

    ranked = {
        realm: sorted(map(rerank, group), key=order)
        for realm, group in selected.items()
    }
    (folder / "ranked.json").write_text(json.dumps(ranked, indent=2) + "\n")
    return ranked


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
