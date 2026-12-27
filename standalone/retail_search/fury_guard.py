"""Reconcile native and model screens using their own equipped baselines."""

from concurrent.futures import ThreadPoolExecutor
import json
import math
import time

from .fury_build import Native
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


def run(root, out, exe, workers):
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
    native = max(1, workers // 3) if fallback else 0

    def verify():
        if not fallback:
            return {}
        screen(
            Native.ENCHANTS.executable(root),
            root / "m52/actors/fury-warrior",
            directory,
            ([cmd] for cmd in fallback),
            20,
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
            20,
            max(1, workers - native),
            bloodlust=True,
            raid="combined,skyfury",
            provisions=True,
        )
        combined = merge(model, dps, fallback, future.result())
    with (out / "rank.jsonl").open("w") as f:
        for cmd, row in rows:
            print(json.dumps([cmd, row, *combined[cmd]]), file=f)
    summary = dict(
        rows=len(rows),
        rust_commands=len(model) - 1,
        native_commands=len(fallback),
        prepare_s=prepared - start,
        ranking_s=time.monotonic() - start,
        screen_trials=20,
        incoming_host_effects_checked=True,
        market_enhancements_searched=False,
        minimum_ilevel_for_oil=120,
        oil_eligibility_verified=False,
        sockets_filled=False,
        complete_market=False,
    )
    (out / "coverage.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary, flush=True)
