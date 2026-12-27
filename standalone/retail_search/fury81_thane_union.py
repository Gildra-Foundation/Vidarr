"""Recheck the union of M81 and Rust Thane finalists, retaining the equipped option."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from .fury81_combat import run as simulate, SEED, SEED_SCREEN
from .fury81_confirm import finalists, validate
from .fury81_screen import commands, plans, N
from .fury81_stats import METADATA, SOURCE, reference
from .fury81_thane import TRIALS, STEM
from .fury81_thane_finalists import SCREEN, CONFIRM, aggregate, batch, compare, verified
from .fury_build import Native
from .fury_report import write

M81_ITEMS = "93c825a9476a255bf19e9e8369e4e78bfdd14fef788c93579b3350abdd761e1a"
NAME = "fury81-thane-m97"


def order(rows, scores):
    return sorted(rows, key=lambda key: (-scores[key]["dps"], rows[key]["cost"], key))


def pools(groups, short):
    for market, checked in groups:
        rows = {}
        for row in sorted(market["rows"], key=lambda r: r["cost"]):
            rows.setdefault(commands(row), row)
        prior = {commands(row) for row in checked}
        screened = order(rows, short)
        current = set(screened[:5])
        if (
            len(current) != 5
            or len(prior) != 5
            or not prior <= rows.keys()
            or () in rows
        ):
            raise ValueError("invalid candidate pool")
        union = {key: rows[key] for key in sorted(prior | current)}
        union[()] = dict(parts=[], cost=0)
        yield market, prior, current, union, screened


def compare_winners(groups, native, long):
    rows = []
    for market, prior, current, union, screened in groups:
        ranked = order(union, native)
        best, runner = ranked[:2]
        previous = next(k for k in ranked if not k or k in prior)
        hybrid = next(k for k in ranked if not k or k in current)
        model = order(union, long)[0]

        def score(key):
            return native[key]["dps"]

        def loss(key):
            return round(100 * (score(best) - score(key)) / score(()), 6)

        rows.append(
            dict(
                snapshot=market["snapshot"],
                realm=market["realm"],
                candidates=len(screened),
                overlap=len(prior & current),
                purchases=len(union) - 1,
                rank_short=screened.index(best) + 1 if best else 0,
                winner_m81=int(best == previous),
                winner_hybrid=int(best == hybrid),
                winner_long=int(best == model),
                dps=round(score(best), 4),
                simc_se=round(native[best]["se"], 4),
                gap=round(score(best) - score(runner), 4),
                gain_pp=round(100 * (score(best) / score(()) - 1), 6),
                loss_short_pp=loss(screened[0]),
                loss_hybrid_pp=loss(hybrid),
                loss_m81_pp=loss(previous),
                loss_long_pp=loss(model),
                copper=union[best]["cost"],
                receipt=(
                    sha256(json.dumps(union[best], sort_keys=True).encode()).hexdigest()
                    if best
                    else "owned"
                ),
            )
        )
    return rows


def metrics(native, short, long, prior):
    rows = compare(native, short, long)
    for row, key in zip(rows, native, strict=True):
        row["gained_with_long_base_pp"] = (
            round(100 * (short[key]["dps"] / long[()]["dps"] - 1), 6) if key else 0.0
        )
        row["error_with_long_base_pp"] = (
            round(
                100
                * (
                    short[key]["dps"] / long[()]["dps"]
                    - native[key]["dps"] / native[()]["dps"]
                ),
                6,
            )
            if key
            else 0.0
        )
        row["source"] = "M81" if key and key in prior else "M97"
    return rows


def table(folder, digest):
    return {
        json.dumps(r["change"], sort_keys=True): r["item"]
        for r in verified(folder / "metadata.jsonl", digest)
        if "item" in r
    }


def run(root, folder, native, exe, out):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    m81 = list(finalists(plans(folder), verified(native / "screen.jsonl", SCREEN)))
    controls = verified(native / "confirm.jsonl", CONFIRM)
    scores = {tuple(row["commands"]): row for row in controls}
    previous = set(scores)
    if (
        previous != {()} | {commands(r) for _, options in m81 for r in options}
        or len(scores) != len(controls)
        or any(row["seed"] != SEED or row["n"] != TRIALS for row in controls)
    ):
        raise ValueError("changed M81 controls")
    items = table(folder, METADATA)
    owned, _ = reference(binary, (), "bare")
    inputs = {(): aggregate(dict(parts=[]), items, owned)}
    for market, _ in m81:
        for row in market["rows"]:
            values = aggregate(row, items, owned)
            if inputs.setdefault(commands(row), values) != values:
                raise ValueError("ambiguous equipment")
    short = batch(exe, inputs, N, SEED_SCREEN)
    groups = list(pools(m81, short))
    jobs = {key: row for _, _, _, union, _ in groups for key, row in union.items()}
    missing = sorted(jobs.keys() - previous)
    print(f"{len(jobs)-1} unique finalists incl {len(missing)} new")
    before = perf_counter()
    base = simulate(binary, (), TRIALS, SEED)
    archived = json.loads((native / "owned.json").read_bytes())
    if (
        base["gear"] != archived["gear"]
        or base["consumes"] != archived["consumes"]
        or any(base[k] != scores[()][k] for k in ("dps", "se", "n", "seed"))
    ):
        raise ValueError("changed native baseline")
    scores[()] = base
    probes = table(native, M81_ITEMS)

    def fresh(key):
        result = simulate(binary, key, TRIALS, SEED)
        validate(jobs[key], result, base, probes)
        return key, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        for index, (key, value) in enumerate(pool.map(fresh, missing), 1):
            scores[key] = value
            print(f"SimC {index}/{len(missing)} {perf_counter()-before:.3f}s")
    if jobs.keys() != scores.keys():
        raise ValueError("incomplete confirmation")
    long = batch(exe, {key: inputs[key] for key in scores}, TRIALS, SEED)
    rows = metrics(scores, short, long, previous)
    with (SOURCE.parent / (STEM + "-finalists.csv")).open() as f:
        for record, expected in zip(
            rows[: len(controls)], csv.DictReader(f), strict=True
        ):
            if any(str(record[k]) != v for k, v in expected.items()):
                raise ValueError("M93 replay changed")
    out.mkdir(exist_ok=True, parents=True)
    write(out / (NAME + "-union.csv"), rows)
    write(out / (NAME + "-markets.csv"), compare_winners(groups, scores, long))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "folder", "native", "exe", "out"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
