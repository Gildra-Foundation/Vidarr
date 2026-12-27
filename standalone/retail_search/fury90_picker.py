"""Time a fresh hybrid or native search over identical physical outfits."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from .fury90_combat import control, line
from .fury90_outfits import Outfit, pools, verify_levels
from .fury90_screen import screen, confirm
from .fury_rank import score

SCREEN_SEED = 207121
FINAL_SEED = 181003


def emit(f, row):
    print(json.dumps(row, separators=(",", ":")), file=f)


def record(scope, key, plan):
    return dict(
        **plan.receipt(scope),
        commands=key,
        total=plan.cost,
        enhancements=plan.enhancements.parts if plan.enhancements else (),
    )


def collect(root, out):
    groups = {}
    jobs = {}
    with (out / "offers.jsonl").open("x") as f, (out / "gear.jsonl").open(
        "x"
    ) as receipts:
        for scope, base, rows in pools(root):
            groups[scope] = rows
            for key, plan in rows.items():
                if len(plan.picks) > 1 or plan.enhancements:
                    plan.verify(root, scope, base)
                    if plan.picks:
                        print(json.dumps(plan.receipt(scope)), file=receipts)
                jobs.setdefault(key, plan)
                emit(f, record(scope, key, plan))
    if len(groups) != 12:
        raise ValueError("unverified realm")
    return groups, jobs


def shortlist(groups, ratios, n):
    def rank(rows, key):
        return -ratios[key], rows[key].cost, key

    return {
        scope: {k: rows[k] for k in sorted(rows, key=lambda key: rank(rows, key))[:n]}
        for scope, rows in groups.items()
    }


def flatten(groups):
    return {k: v for rows in groups.values() for k, v in rows.items()}


def ratios(jobs, scores):
    if scores.keys() != jobs.keys() | {()}:
        raise ValueError("incomplete SimC results")
    for key, plan in jobs.items():
        verify_levels(plan, scores[key])
    return {k: row["dps"] / row["base"] for k, row in scores.items() if k}


def split_workers(workers, supported, native):
    """First-pass split only, keeping at least one worker on each live stream.

    M88: 44.25 s × 2 workers / 16,677 commands in Rust (including reuse),
    44.45 s × 4 / 852 for native. Use this measured 39:1 CPU ratio only
    for scheduling. Joint proposals have a much higher fallback fraction.
    """
    if workers < 2 or not native:
        return 0
    share = 39 * native
    return min(workers - 1, max(1, round(workers * share / (share + supported))))


def resolved(plan, owned, passive):
    """Only incoming combat metadata may change. Keep the physical search intact."""
    if passive is None or all(p.item is not None for p in plan.picks):
        return plan
    candidate = passive.resolve(plan, owned)
    if candidate is None:
        return plan
    from dataclasses import replace

    if (
        len(plan.picks) != len(candidate.picks)
        or plan.parts != candidate.parts
        or plan.enhancements != candidate.enhancements
        or any(
            new.item is None
            or new.item.ident != new.equip["itemId"]
            or replace(new, item=old.item) != old
            or (old.item is not None and old.item != new.item)
            for old, new in zip(plan.picks, candidate.picks, strict=True)
        )
    ):
        raise ValueError("invalid passive resolution")
    return candidate


def predict(
    root,
    out,
    jobs,
    exe,
    workers,
    n,
    *,
    balance=False,
    passive=None,
    hunt=None,
    expected=False,
):
    raw, owned = control()
    out.mkdir()
    actor = out / "actor.simc"
    actor.write_text(raw)
    inputs = {(): line(owned, {})}
    fallback = {}
    recovered = decks = 0
    for key, plan in jobs.items():
        candidate = resolved(plan, owned, passive)
        recovered += candidate is not plan
        value = candidate.inputs(owned)
        if value is None and hunt is not None:
            value = hunt.inputs(plan, owned)
            decks += value is not None
        if value is None:
            fallback[key] = plan
        else:
            inputs[key] = value
    nw = max(1, workers // 2) if fallback and workers > 1 else 0

    if nw and expected:
        nw = workers - 1
    elif balance and nw:
        nw = split_workers(workers, len(inputs) - 1, len(fallback))

    times = {}

    def native():
        start = perf_counter()
        values = (
            ratios(
                fallback,
                screen(
                    root,
                    out / "fallback",
                    fallback,
                    max(20, n),
                    SCREEN_SEED,
                    max(1, nw),
                    balance=balance,
                ),
            )
            if fallback
            else {}
        )

        times["native_s"] = perf_counter() - start
        return values

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(native) if nw else None
        start = perf_counter()
        if expected:
            from .fury90_expected import evaluate

            values = evaluate(exe, actor, inputs.values())
        else:
            values = score(
                exe,
                actor,
                inputs.values(),
                n,
                workers - nw,
                bloodlust=True,
                raid="combined,skyfury",
                provisions=True,
            )
        times["rust_s"] = perf_counter() - start
        predictions = future.result() if nw else native()
    times.update(
        rust_workers=1 if expected else workers - nw,
        native_workers=max(1, nw) if fallback else 0,
        concurrent=bool(nw),
        native_jobs=len(fallback),
        rust_jobs=len(inputs) - 1,
    )
    if passive is not None:
        times["recovered"] = recovered
    if hunt is not None:
        times["hunt"] = decks
    (out / "screen-times.json").write_text(json.dumps(times, indent=2) + "\n")
    with (out / "rust.jsonl").open("x") as f:
        for key, dps in zip(inputs, values, strict=True):
            emit(f, dict(commands=key, dps=dps, base=values[0], n=0 if expected else n))
            if key:
                predictions[key] = dps / values[0]
    if predictions.keys() != jobs.keys():
        raise ValueError("incomplete hybrid results")
    print(
        "formula" if expected else "hybrid",
        0 if expected else n,
        "Rust",
        len(inputs) - 1,
        "SimC",
        len(fallback),
        flush=True,
    )
    return predictions


def native(root, out, jobs, workers, bare):
    # The independent bare run can be attached for an offline comparison.
    # This mode is always marked as split and excluded from fresh timings.
    if not bare:
        return ratios(
            jobs, screen(root, out / "screen", jobs, 20, SCREEN_SEED, workers)
        )
    with (bare / "scores.jsonl").open() as f:
        initial = {tuple(r.pop("commands")): r for r in map(json.loads, f)}
    singles = {
        k: v for k, v in jobs.items() if len(v.picks) == 1 and not v.enhancements
    }
    if any(v["seed"] != SCREEN_SEED or v["n"] != 20 for v in initial.values()):
        raise ValueError("invalid native sample")
    extra = {k: v for k, v in jobs.items() if k not in singles}
    result = screen(root, out / "extra", extra, 20, SCREEN_SEED, workers)
    if initial[()] != result[()]:
        raise ValueError("different equipped control")
    return ratios(singles, initial) | ratios(extra, result)


def run(
    root,
    out,
    exe,
    workers,
    bare,
    balance=False,
    *,
    overlap=False,
    pairs=None,
    passive=False,
    refinement=200,
    planner=None,
    incoming=False,
    hunt=False,
    expected=False,
):
    if expected and (not exe or planner != exe or not incoming or not hunt):
        raise ValueError(
            "formula search requires one executable for all stages of a verified mixed search"
        )
    if hunt and not (passive and pairs and exe):
        raise ValueError("Hunt requires a joint hybrid with passive checks")
    if (planner and not pairs) or (incoming and not planner):
        raise ValueError("host pricing requires a joint search and a basket planner")
    if refinement not in (200, 1000) or (refinement != 200 and not (exe and pairs)):
        raise ValueError("extended refinement requires the joint hybrid path")
    if workers < 1 or (exe and bare) or (balance and not exe) or (pairs and bare):
        raise ValueError("workers or mode")
    start = perf_counter()
    out.mkdir(parents=True)
    groups, jobs = collect(root, out)
    baskets = upgrades = None
    if planner:
        from .fury90_enhanced_search import prepare

        baskets, weights, dps = prepare(
            root, out, groups, jobs, planner, workers, expected=expected
        )
    policy = None
    if passive:
        if not (exe and pairs):
            raise ValueError("passive checks require the joint hybrid path")
        from .fury90_passive import Passive

        policy = Passive(root)
    deck = None
    if hunt:
        from .fury90_hunt import Hunt

        deck = Hunt(root)
    ready = perf_counter()
    print("prepared", len(jobs), ready - start, flush=True)
    first = (
        predict(
            root,
            out / "first",
            jobs,
            exe,
            workers,
            10,
            balance=balance,
            passive=policy,
            hunt=deck,
            expected=expected,
        )
        if exe
        else native(root, out, jobs, workers, bare)
    )
    extension = None
    if pairs:
        from .fury90_joint import augment

        proposed = perf_counter()
        print("projecting pairs", proposed - ready, flush=True)
        if incoming:
            from .fury90_mixed import Mixed

            upgrades = Mixed(root, out, weights, dps)
        extra, extension = augment(
            root, out, groups, first, pairs, **({"mixed": upgrades} if incoming else {})
        )
        expanded = perf_counter()
        print("additional", len(extra), expanded - proposed, flush=True)
        if extra:
            ratings = (
                predict(
                    root,
                    out / "joint",
                    extra,
                    exe,
                    workers,
                    10,
                    balance=balance,
                    passive=policy,
                    hunt=deck,
                    expected=expected,
                )
                if exe
                else native(root, out / "joint", extra, workers, None)
            )
            if first.keys() & ratings.keys() or ratings.keys() != extra.keys():
                raise ValueError("incomplete joint screen")
            first.update(ratings)
            jobs = jobs | extra
        extension.update(
            project_s=expanded - proposed, combat_s=perf_counter() - expanded
        )
    mid = perf_counter()
    top = shortlist(groups, first, 16)
    if planner:
        from .fury90_enhanced_search import retain

        retain(top, groups)
    print("refining", len(flatten(top)), mid - ready, flush=True)
    second = (
        predict(
            root,
            out / "second",
            flatten(top),
            exe,
            workers,
            refinement,
            passive=policy,
            hunt=deck,
            expected=expected,
        )
        if exe
        else ratios(
            flatten(top),
            screen(root, out / "second", flatten(top), 200, SCREEN_SEED, workers),
        )
    )
    finalists = shortlist(top, second, 5)
    selected = flatten(finalists)
    rank = perf_counter()
    print("confirming", len(selected), rank - mid, flush=True)
    scores = confirm(
        root, out / "final", selected, 750, FINAL_SEED, workers, overlap=overlap
    )
    final = ratios(selected, scores)
    with (out / "choices.jsonl").open("x") as f:
        for scope, rows in finalists.items():
            if len(rows) != 5:
                raise ValueError("incomplete top five")
            winner = min(
                [(), *rows],
                key=lambda k: (-final.get(k, 1), rows[k].cost if k else 0, k),
            )
            for i, (k, v) in enumerate([((), Outfit((), ())), *rows.items()]):
                emit(
                    f,
                    dict(
                        **v.receipt(scope),
                        total=v.cost,
                        commands=k,
                        rank=i,
                        selected=k == winner,
                        first=first.get(k, 1),
                        second=second.get(k, 1),
                        **{a: b for a, b in scores[k].items() if a != "commands"},
                    ),
                )
    end = perf_counter()
    info = dict(
        mode=(
            "balanced"
            if balance
            else "hybrid" if exe else "split" if bare else "native"
        ),
        workers=workers,
        offers=sum(map(len, groups.values())),
        jobs=len(jobs),
        refined=len(flatten(top)),
        finalists=len(selected),
        prepare=ready - start,
        screen=mid - ready,
        refine=rank - mid,
        confirm=end - rank,
        total=end - start,
        offers_sha256=sha256((out / "offers.jsonl").read_bytes()).hexdigest(),
    )
    if expected:
        info["mode"] = "formula"
    if baskets:
        info["baskets"] = baskets
    if incoming:
        info["incoming"] = upgrades.manifest
    if extension:
        info["extension"] = extension
        info["refinement"] = refinement
    (out / "run.json").write_text(json.dumps(info, indent=2) + "\n")
    print(info, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument(
        "--balance",
        action="store_true",
        help="M82 hybrid only, allocate two thirds of the workers to native fallbacks",
    )
    group = p.add_mutually_exclusive_group()
    group.add_argument(
        "--exe", type=Path, help="fresh hybrid, otherwise independent native run"
    )
    group.add_argument("--bare", type=Path, help="offline native comparison only")
    run(**vars(p.parse_args()))
