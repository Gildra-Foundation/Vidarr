"""One fresh end-to-end pass over the fixed M81 auction experiment."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import os
import subprocess
from time import perf_counter

from .fury81_allocations import probe
from .fury81_combat import baseline, run as native, SEED
from .fury81_confirm import validate
from .fury81_probe import PROFILE
from .fury81_screen import commands, plans, screen
from .fury81_stats import METADATA
from .fury81_thane import TRIALS
from .fury81_thane_union import order, table
from .fury_build import Native
from .fury_report import write

WEB = PROFILE.parents[2] / "apps/web"


def replay(root, out, script, filename):
    with (out / filename).open("x") as target:
        subprocess.run(
            [
                "node",
                "--experimental-transform-types",
                "--no-warnings",
                "--import",
                "./tests/auction/resolve.mjs",
                f"scripts/{script}-auction-fury81.mjs",
                out,
            ],
            cwd=WEB,
            stdout=target,
            check=True,
            timeout=300,
            env=dict(os.environ, GILDRA_GEAR_WASM=str(root / "market-wasm/gear.wasm")),
        )


def shortlist(markets, predicted, forced):
    picks = []
    exact = set()
    for market in markets:
        by_command = {}
        for row in sorted(market["rows"], key=lambda r: r["cost"]):
            by_command.setdefault(commands(row), row)
        pool = set(by_command)
        if (
            not pool == ((pool & predicted.keys()) | (pool & forced))
            or pool & predicted.keys() & forced
        ):
            raise ValueError("unscored or ambiguous receipts")
        eligible = {k: by_command[k] for k in pool - forced}
        ordered = order(eligible, predicted)
        selected = {k: by_command[k] for k in ordered[:5] + sorted(pool & forced)}
        exact.update(selected)
        selected[()] = dict(parts=[], cost=0)
        picks.append((market, selected, ordered))
    if not forced <= exact:
        raise ValueError("lost fallback job")
    return picks, exact


def confirm(binary, out, jobs, selected, base, metadata):
    def one(key):
        result = native(binary, key, TRIALS, SEED)
        validate(jobs[key], result, base, metadata)
        return key, {field: result[field] for field in ("dps", "se", "n", "seed")}

    scores = {(): {field: base[field] for field in ("dps", "se", "n", "seed")}}
    with ThreadPoolExecutor(max_workers=2) as pool, (out / "confirmed.jsonl").open(
        "x"
    ) as f:
        print(json.dumps(dict(commands=[], **scores[()])), file=f)
        for i, (key, data) in enumerate(pool.map(one, sorted(selected)), 1):
            scores[key] = data
            print(json.dumps(dict(commands=key, **data)), file=f, flush=True)
            print("confirmed", i, len(selected), flush=True)
    return scores


def summarize(picks, confirmed, forced):
    rows = []
    for market, pool, ordered in picks:
        best = order(pool, confirmed)[0]
        result = confirmed[best]
        row = pool[best]
        rows.append(
            dict(
                snapshot=market["snapshot"],
                realm=market["realm"],
                receipts=len(market["rows"]),
                shortlisted=min(5, len(ordered)),
                fallback=len(pool.keys() & forced),
                checked=len(pool),
                winner_position=ordered.index(best) + 1 if best in ordered else 0,
                copper=row["cost"],
                dps=round(result["dps"], 4),
                se=round(result["se"], 4),
                gain_pp=round(100 * (result["dps"] / confirmed[()]["dps"] - 1), 6),
                receipt=(
                    sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
                    if best
                    else "owned"
                ),
            )
        )
    return rows


def run(root, out, allocations, exe=None):
    from .fury81_levels import check

    out.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    last = started
    timing = {}

    def stage(name):
        nonlocal last
        now = perf_counter()
        timing[name] = now - last
        last = now
        print(name, timing[name], flush=True)

    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    replay(root, out, "replay", "raw.jsonl")
    stage("archives")
    probe(root, out, allocations)
    check(out, root / "m68/scaling/inputs")
    stage("metadata")
    baseline(binary, out)
    base = json.loads((out / "owned.json").read_bytes())
    stage("equipped")
    replay(root, out, "verify", "plans.jsonl")
    markets = plans(out)
    jobs = {commands(r): r for market in markets for r in market["rows"]}
    metadata = table(out, METADATA)
    stage("make_receipts")
    if exe:
        from .fury81_hybrid import predict

        scores, forced = predict(binary, exe, jobs, metadata, out)
    else:
        screen(root, out)
        scores = {
            tuple(row["commands"]): row
            for row in map(json.loads, (out / "screen.jsonl").read_text().splitlines())
        }
        forced = set()
    picks, required = shortlist(markets, scores, forced)
    stage("screen")
    results = confirm(binary, out, jobs, required, base, metadata)
    write(out / "picks.csv", summarize(picks, results, forced))
    stage("confirm")
    timing.update(
        receipts=sum(len(m["rows"]) for m in markets),
        distinct=len(jobs),
        native_extra=len(forced),
        confirmed=len(results),
        mode="hybrid" if exe else "native",
    )
    (out / "stages.json").write_text(json.dumps(timing))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "out", "allocations"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    p.add_argument("--exe", type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
