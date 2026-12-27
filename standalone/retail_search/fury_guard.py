"""Reconcile native and model screens using their own equipped baselines."""

from concurrent.futures import ThreadPoolExecutor
import json
import math
import time

from .fury_build import Native
from .fury_combinations import order
from .fury_coverage import coverage
from .fury_rank import score, retained, SQUISH_ANSWERS
from .fury_screen import run as screen, offers
from .fury_slot_combat import build, profile
from .fury_verify import results
from .market_effects import digest


def route(rows, reasons, encode):
    if set(reasons) != {cmd for cmd, _ in rows} or "" in reasons:
        raise ValueError("unaccounted market command")
    model = {"": retained(encode([]), [], venom=True)}
    fallback = {}
    for cmd, row in rows:
        if reasons[cmd]:
            fallback[cmd] = reasons[cmd]
            continue
        change = [(row[3], row[1])]
        line = retained(encode(change), change, venom=True)
        if model.setdefault(cmd, line) != line:
            raise ValueError("ambiguous simulator change")
    return model, fallback


def merge(model, dps, fallback, checks):
    # Retain both raw scores. Order by gain relative to each engine's own
    # equipped control so that a baseline offset cannot favor either path.
    if set(checks) != {(cmd,) for cmd in fallback} or set(fallback) & model.keys():
        raise ValueError("incomplete or overlapping fallback")
    if len({x[1] for x in checks.values()}) > 1:
        raise ValueError("inconsistent fallback baseline")
    scores = dict(zip(model, dps, strict=True))
    combined = {cmd: (value, scores[""]) for cmd, value in scores.items() if cmd}
    for cmd in fallback:
        value, base, _ = checks[cmd,]
        combined[cmd] = value, base
    if not all(0 < x < math.inf for pair in combined.values() for x in pair):
        raise ValueError("invalid combat results")
    return combined


def compute(
    root,
    exe,
    actor,
    directory,
    model,
    fallback,
    workers,
    rust_trials,
    native_trials,
    native_workers,
):
    # A single worker handles the native jobs first. Otherwise both paths
    # run concurrently within the same overall worker budget.
    native = max(1, min(native_workers, workers - 1)) if fallback else 0

    def verify():
        if not fallback:
            return {}
        screen(
            Native.ENCHANTS.executable(root),
            root / "m52/actors/fury-warrior",
            directory,
            ([cmd] for cmd in fallback),
            native_trials,
            207121,
            native,
            version=Native.ENCHANTS,
        )
        return results(directory)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(verify)
        if workers == 1:
            future.result()
        dps = score(
            exe,
            actor,
            list(model.values()),
            rust_trials,
            max(1, workers - native),
            bloodlust=True,
            raid="combined,skyfury",
            provisions=True,
        )
        combined = merge(model, dps, fallback, future.result())
    return combined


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


def refine(root, exe, folder, workers, actor, groups, model, fallback):
    BREADTH = 16
    DEPTH = 200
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
    values = compute(
        root,
        exe,
        actor,
        folder / "fallback",
        chosen,
        extra,
        workers,
        DEPTH,
        DEPTH,
        min(len(extra), workers // 2),
    )

    def rerank(row):
        dps, base = values[row["commands"][0]]
        return dict(row, ratio=dps / base)

    ranked = {
        realm: sorted(map(rerank, group), key=order)
        for realm, group in selected.items()
    }
    (folder / "ranked.json").write_text(json.dumps(ranked, indent=2) + "\n")
    return ranked


def run(root, out, exe, workers, *, adaptive=None):
    start = time.monotonic()
    if workers < 1:
        raise ValueError("need a worker")
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unverified market allocations")
    out.mkdir(exist_ok=True, parents=True)
    actor = out / "actor.simc"
    actor.write_text(profile())
    rows = list(offers(root / "m49/catalog", root / "m62/staged/rust.jsonl"))
    model, fallback = route(
        rows, coverage(root, rows), build(root / "m60/coated.txt", answers)
    )
    directory = out / "fallback"
    directory.mkdir(exist_ok=False)
    (directory / "reasons.json").write_text(json.dumps(fallback, indent=2) + "\n")
    prepared = time.monotonic()
    depth = adaptive if adaptive is not None else 20
    combined = compute(
        root,
        exe,
        actor,
        directory,
        model,
        fallback,
        workers,
        depth,
        20,
        workers // (2 if adaptive else 3),
    )

    with (out / "rank.jsonl").open("w") as f:
        for cmd, row in rows:
            print(json.dumps([cmd, row, *combined[cmd]]), file=f)
    summary = dict(
        rows=len(rows),
        rust_commands=len(model) - 1,
        native_commands=len(fallback),
        prepare_s=prepared - start,
        ranking_s=time.monotonic() - start,
        rust_trials=depth,
        native_trials=20,
        incoming_host_effects_checked=True,
        market_enhancements_searched=False,
        minimum_ilevel_for_oil=120,
        oil_eligibility_verified=False,
        sockets_filled=False,
        complete_market=False,
    )
    (out / "coverage.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary, flush=True)
    return actor, model, fallback
