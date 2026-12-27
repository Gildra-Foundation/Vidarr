"""Audit the two independent M69 screening paths and their 750-fight finals."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean
from .fury_combinations import singletons
from .fury_picker import decisions
from .fury_report import write


def verified(folder):
    groups = singletons(folder / "rank.jsonl")
    with (folder / "confirm.jsonl").open() as f:
        checks = list(map(json.loads, f))
    if any((r["n"], r["seed"]) != (750, 181003) for r in checks):
        raise ValueError("unexpected finalists sample")
    # Require exactly the original five per realm plus the separate baseline.
    reports = {r["realm"]: r for r in decisions(groups, checks)}
    if len(reports) != 7 or any(len(r["finalists"]) != 5 for r in reports.values()):
        raise ValueError("incomplete finalist list")
    return groups, reports, {tuple(r["cmd"]): r for r in checks}


def compare(hybrid, native):
    rust, fast, checks = verified(hybrid)
    simc, full, reference = verified(native)
    if any(reference[k] != checks[k] for k in checks.keys() & reference.keys()):
        raise ValueError("inconsistent standalone fights")
    checks.update(reference)
    for realm, rows in rust.items():
        rank = {tuple(r["commands"]): i for i, r in enumerate(rows, 1)}
        expected = simc[realm][:5]
        winner = full[realm]["finalists"][0]
        selected = fast[realm]["finalists"][0]
        # Items can appear in either weapon slot or have multiple bonus lists.
        key = next(
            tuple(r["commands"])
            for r in expected
            if r["parts"][0][:3] == [winner["slot"], winner["key"], winner["auction"]]
        )
        fallback = max(selected["dps"], checks[()]["dps"])
        best = max(winner["dps"], checks[()]["dps"])
        delta = 100 * (winner["dps"] - selected["dps"]) / checks[()]["dps"]
        yield dict(
            realm=realm,
            commands=len(rows),
            hybrid_item=selected["item"],
            hybrid_slot=selected["slot"],
            hybrid_gain_pp=round(selected["gain_pp"], 5),
            simc_item=winner["item"],
            simc_slot=winner["slot"],
            simc_gain_pp=round(winner["gain_pp"], 5),
            rust_rank=rank.get(key, ""),
            hit=int(rank.get(key, 6) <= 5),
            overlap=sum(rank.get(tuple(r["commands"]), 6) <= 5 for r in expected),
            best_swap_gap_pp=round(delta, 5),
            keep_hybrid=int(fallback == checks[()]["dps"]),
            keep_simc=int(best == checks[()]["dps"]),
            purchase_gap_pp=round(100 * (best - fallback) / checks[()]["dps"], 5),
        )


def metrics(hybrid, native):
    checks = verified(hybrid)[2] | verified(native)[2]
    base = checks.pop(())["dps"]
    seen = {}
    groups = defaultdict(list)
    with (hybrid / "rank.jsonl").open() as a, (native / "rank.jsonl").open() as b:
        for x, y in zip(map(json.loads, a), map(json.loads, b), strict=True):
            if x[:2] != y[:2]:
                raise ValueError("different candidate inputs")
            cmd, row, dps, rust_base = x
            sim, ref = y[2:]
            error = (100 * (dps / rust_base - sim / ref), 100 * abs(dps / sim - 1))
            groups["ALL"].append(error)
            groups[row[3]].append(error)
            if cmd in seen:
                if seen[cmd] != (x[2:], y[2:]):
                    raise ValueError("inconsistent duplicate")
                continue
            seen[cmd] = (x[2:], y[2:])
            groups["UNIQUE"].append(error)
            if (cmd,) in checks:
                actual = checks[(cmd,)]["dps"]
                groups["FINALISTS"].append(
                    (
                        100 * (dps / rust_base - actual / base),
                        100 * abs(dps / actual - 1),
                    )
                )
    if (
        len(groups["ALL"]) != 17421
        or len(seen) != 15048
        or len(groups["FINALISTS"]) != len(checks)
    ):
        raise ValueError("incomplete comparison")
    for slot, values in sorted(groups.items()):
        gains, dps = zip(*values)
        yield dict(
            slot=slot,
            n=len(values),
            rust_base=round(rust_base, 2),
            simc_base=round(base if slot == "FINALISTS" else ref, 2),
            gain_bias_pp=round(mean(gains), 5),
            gain_mae_pp=round(mean(map(abs, gains)), 5),
            gain_max_pp=round(max(map(abs, gains)), 5),
            dps_mae_pct=round(mean(dps), 5),
            within_1pct=sum(v <= 1 for v in dps),
            within_2pct=sum(v <= 2 for v in dps),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("bench", type=Path)
    p.add_argument("docs", type=Path)
    a = p.parse_args()
    args = (a.bench / "hybrid", a.bench / "native")
    for fn, label in ((compare, "decisions"), (metrics, "slots")):
        write(a.docs / f"fury-{label}-m69.csv", list(fn(*args)))
