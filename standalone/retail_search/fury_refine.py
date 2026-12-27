"""Measure how much of the M69 ranking error survives a second Rust pass.

Revisit the top 64 unique combat inputs per realm. Label equal inputs after
scoring, and prefer their cheapest representative in the five native fights.
The candidate universe is unchanged. No native score is an input to ranking.
"""

import argparse
import json
from pathlib import Path
import time

from .fury_build import Native
from .fury_combinations import singletons, order
from .fury_confirm import run as confirm
from .fury_rank import score, retained, SQUISH_ANSWERS
from .fury_slot_combat import build, profile
from .fury_picker import decisions
from .market_effects import digest


def refine(rows, encode, breadth):
    selected = {}
    seen = set()
    for pos, r in enumerate(rows, 1):
        slot, key, *_ = r["parts"][0]
        changes = [(slot, key)]
        line = retained(encode(changes), changes)
        if pos <= 5:
            seen.add(line)
        # Input rows are sorted by descending score and then ascending cost.
        if line not in selected:
            selected[line] = r
        if len(selected) >= breadth and pos >= 5:
            break
    return selected, len(seen)


def run(root, exe, out, workers):
    out.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unexpected budgets")
    encode = build(root / "m60/coated.txt", answers)
    path = root / "m69/bench/hybrid/rank.jsonl"
    groups = singletons(path)
    with path.open() as f:
        source = {
            (cmd, row[0], row[1], row[2][0]): row for cmd, row, *_ in map(json.loads, f)
        }
    actor = out / "actor.simc"
    actor.write_text(profile())
    inputs = {retained(encode([]), []): None}
    short = {}
    for realm, rows in groups.items():
        selected, distinct = refine(rows, encode, 64)
        print("inputs", realm, distinct, len(selected), flush=True)
        short[realm] = selected
        inputs.update(dict.fromkeys(selected))
    scores = dict(
        zip(
            inputs,
            score(exe, actor, list(inputs), 200, workers, bloodlust=True),
            strict=True,
        )
    )
    base = next(iter(scores.values()))
    ranked = {}
    with (out / "rank.jsonl").open("w") as f:
        for realm, selected in short.items():
            ranked[realm] = []
            for line, r in selected.items():
                slot, key, auction, price, item = r["parts"][0]
                row = source[r["commands"][0], realm, key, auction]
                print(json.dumps([r["commands"][0], row, scores[line], base]), file=f)
                ranked[realm].append(dict(r, ratio=scores[line] / base))
            ranked[realm].sort(key=order)
    ready = time.monotonic()
    confirm(
        root,
        out,
        750,
        workers,
        181003,
        commands=[r["commands"] for rows in ranked.values() for r in rows[:5]],
        version=Native.DROPS,
    )
    with (out / "confirm.jsonl").open() as f:
        result = list(decisions(ranked, list(map(json.loads, f))))
    (out / "decisions.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        "unique",
        len(inputs),
        "rank_s",
        ready - start,
        "total_s",
        time.monotonic() - start,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "out"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
