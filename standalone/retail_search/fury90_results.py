"""Reconcile shortlist decisions at 750 fights and cross-check them at 2,000."""

import argparse
from collections import defaultdict
import json
from hashlib import sha256
from pathlib import Path
from statistics import mean

from .fury90_audit import OFFERS, N, SEED, read_scores, reference
from .fury_report import write


def key(row):
    return tuple(row["commands"])


def code(k):
    return sha256("\n".join(k).encode()).hexdigest()[:16] if k else "equipped"


def gain(r):
    return (r["dps"] / r["base"] - 1) * 100


def measure(r, n):
    return 100 * (r["dps"] / n["dps"] - 1), gain(r) - gain(n)


def summary(name, sample, native):
    errors = [measure(v, native[k]) for k, v in sample.items() if k]
    dps, gains = zip(*errors)
    return dict(
        sample=name,
        n=len(errors),
        dps_mae_pct=round(mean(map(abs, dps)), 6),
        dps_max_pct=round(max(map(abs, dps)), 6),
        gain_mae_pp=round(mean(map(abs, gains)), 6),
        gain_max_pp=round(max(map(abs, gains)), 6),
    )


def group(row):
    if row["enhancements"]:
        if row["parts"]:
            return "mixed"
        return "jewelry" if len(row["enhancements"]) > 1 else "single_enhancement"
    if len(row["parts"]) > 1:
        return "joint"
    return row["parts"][0][0]


def offers(path):
    if sha256(path.read_bytes()).hexdigest() != OFFERS:
        raise ValueError("unmatched receipts")
    groups = defaultdict(dict)
    with path.open() as f:
        for row in map(json.loads, f):
            g = groups[row["snapshot"], row["realm"]]
            k = key(row)
            if k in g:
                raise ValueError("duplicate realm command")
            g[k] = row
    return groups


def choices(folder, groups):
    scores = read_scores(folder / "final/scores.jsonl")
    decisions = defaultdict(dict)
    with (folder / "choices.jsonl").open() as f:
        for r in map(json.loads, f):
            k = key(r)
            scope = r["snapshot"], r["realm"]
            d = decisions[scope]
            if (
                k in d
                or r["n"] != 750
                or r["dps"] != scores[k]["dps"]
                or r["total"] != (groups[scope][k]["total"] if k else 0)
            ):
                raise ValueError("invalid native finalist")
            d[k] = r
    if groups.keys() != decisions.keys():
        raise ValueError("incomplete markets")
    for d in decisions.values():
        if (
            len(d) != 6
            or d[()]["rank"] != 0
            or {v["rank"] for v in d.values()} != set(range(6))
        ):
            raise ValueError("five challengers and equipped required")
        expected = min(d, key=lambda k: (-gain(d[k]), d[k]["total"], k))
        if [k for k in d if d[k]["selected"]] != [expected]:
            raise ValueError("winner mismatch")
    return decisions


def compare(groups, hybrid, reference, long):
    for scope, rows in groups.items():
        h, r = hybrid[scope], reference[scope]
        x = next(k for k in h if h[k]["selected"])
        y = next(k for k in r if r[k]["selected"])
        pool = (rows.keys() & long.keys()) | {()}
        if not (h.keys() | r.keys()) <= pool:
            raise ValueError("missing final controls")
        price = lambda k: rows[k]["total"] if k else 0
        best = lambda keys: min(keys, key=lambda k: (-gain(long[k]), price(k), k))
        z = best(pool)
        yield dict(
            snapshot=scope[0],
            realm=scope[1],
            offers=len(rows),
            max_slots=max(len(p["parts"]) for p in rows.values()),
            hybrid=code(x),
            reference=code(y),
            ref_rank_in_hybrid=h[y]["rank"] if y in h else "",
            same_750=int(x == y),
            hybrid_750_pct=round(gain(h[x]), 6),
            ref_750_pct=round(gain(r[y]), 6),
            hybrid_copper=price(x),
            ref_copper=price(y),
            long_checked=len(pool) - 1,
            long_best=code(z),
            long_copper=price(z),
            long_rank_in_hybrid=h[z]["rank"] if z in h else "",
            long_rank_in_ref=r[z]["rank"] if z in r else "",
            long_gain_pct=round(gain(long[z]), 6),
            hybrid_long_pct=round(gain(long[x]), 6),
            ref_long_pct=round(gain(long[y]), 6),
            hybrid_loss_pp=round(gain(long[z]) - gain(long[x]), 6),
            hybrid_pool_loss_pp=round(gain(long[z]) - gain(long[best(h)]), 6),
        )


def run(folder, docs):
    groups = offers(folder / "hybrid/offers.jsonl")
    h = choices(folder / "hybrid", groups)
    r = choices(folder / "reference", groups)
    long = read_scores(folder / "audit/long/scores.jsonl")
    rust = read_scores(folder / "audit/rust.jsonl")
    labels = {
        key(v): v["labels"]
        for v in map(
            json.loads, (folder / "audit/selection.jsonl").read_text().splitlines()
        )
    }
    native = reference(folder)
    short = read_scores(folder / "hybrid/first/rust.jsonl")
    fallback = read_scores(folder / "hybrid/first/fallback/scores.jsonl")
    jobs = {k: v for rows in groups.values() for k, v in rows.items()}
    if (
        native.keys() != jobs.keys() | {()}
        or short.keys() | fallback.keys() != native.keys()
        or short.keys() & fallback.keys() != {()}
        or any(v != native[k] for k, v in fallback.items())
    ):
        raise ValueError("inconsistent fallback or native pool")
    if (
        long.keys() != labels.keys() | {()}
        or rust.keys() != long.keys() & short.keys()
        or any(v["n"] != N or v["seed"] != SEED for v in long.values())
        or any(v["n"] != N for v in rust.values())
    ):
        raise ValueError("incomplete holdout")
    write(docs / "fury90-decisions-m82.csv", list(compare(groups, h, r, long)))
    details = []
    for k, v in long.items():
        dps, delta = measure(rust[k], v) if k in rust else (None, None)
        details.append(
            dict(
                id=code(k),
                group=group(jobs[k]) if k else "equipped",
                labels="|".join(labels.get(k, [])),
                screen_simc_pct=round(gain(native[k]), 6),
                simc=round(v["dps"], 4),
                se=round(v["se"], 4),
                simc_pct=round(gain(v), 6),
                rust=round(rust[k]["dps"], 4) if k in rust else "",
                dps_error_pct=round(dps, 6) if dps is not None else "",
                gain_error_pp=round(delta, 6) if delta is not None else "",
                commands="|".join(k),
            )
        )
    write(docs / "fury90-long-m82.csv", details)
    summaries = []
    for name, sample, baseline in (("screen", short, native), ("long", rust, long)):
        summaries.append(summary(name, sample, baseline))
        for g in sorted({group(jobs[k]) for k in sample if k}):
            subset = {k: v for k, v in sample.items() if k and group(jobs[k]) == g}
            summaries.append(summary(name + "_" + g, subset, baseline))
    for mode in ("hybrid", "reference"):
        subset = {k: v for k, v in rust.items() if mode in labels.get(k, ())}
        summaries.append(summary("long_" + mode + "_finalists", subset, long))
    write(docs / "fury90-accuracy-m82.csv", summaries)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("docs", type=Path)
    run(**vars(p.parse_args()))
