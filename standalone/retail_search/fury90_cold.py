"""Start with pinned compressed auctions in a fresh directory, including native metadata."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter

from .fury90_audit import OFFERS
from .fury90_gems_probe import WEB, run as gems
from .fury90_market import probe
from .fury90_market_join import join
from .fury90_picker import run as pick
from .fury_build import Native


def node(script, output, *args):
    with output.open("xb") as f:
        subprocess.run(
            [
                "node",
                "--experimental-transform-types",
                "--no-warnings",
                "--import",
                "./tests/auction/resolve.mjs",
                "scripts/" + script + ".mjs",
                *args,
            ],
            cwd=WEB,
            stdout=f,
            check=True,
        )


def run(root, out, exe, workers, allocations=None):
    if allocations and not exe:
        raise ValueError("Rust allocation replay requires a hybrid picker")
    if workers < 2:
        raise ValueError("two or more workers required")
    start = perf_counter()
    out.mkdir(parents=True)
    target = Native.ENCHANTS.executable(out)
    target.parent.mkdir(parents=True)
    target.symlink_to(Native.ENCHANTS.executable(root).resolve(strict=True))
    market = out / "m82/market"
    market.mkdir(parents=True)

    def stage(task, *args):
        t = perf_counter()
        task(*args)
        duration = perf_counter() - t
        print(task.__name__, duration, flush=True)
        return duration

    with ThreadPoolExecutor(max_workers=1) as pool:
        jewelry = pool.submit(stage, gems, out, out / "gem-coverage.csv")
        intake = stage(node, "replay-auction-fury90", market / "raw.jsonl")
        if allocations:
            from .fury90_fast import ownership, probe as local

            metadata = stage(local, root, market, workers - 1, allocations)
            links = stage(ownership, market)
        else:
            # M69 contributes only diagnostic match flags on the original M83 path.
            metadata = stage(probe, out, market, workers - 1)
            links = stage(join, root, market)
        select = stage(node, "select-auction-fury90", market / "eligible.jsonl", market)
        commodity = jewelry.result()
    ready = perf_counter()
    folder = out / "picker"
    pick(out, folder, exe, workers, None, balance=bool(exe))
    final = perf_counter()
    offers = folder / "offers.jsonl"
    if sha256(offers.read_bytes()).hexdigest() != OFFERS:
        raise ValueError("unexpected physical market or seed pool")
    audit = stage(
        node, "verify-auction-fury90-gems", out / "receipts.csv", out / "m82", offers
    )
    durations = dict(
        mode="allocations" if allocations else "hybrid" if exe else "native",
        workers=workers,
        read_s=intake,
        stats_s=metadata,
        diagnostics_s=links,
        select_s=select,
        jewelry_parallel_s=commodity,
        preparation_s=ready - start,
        combat_search_s=final - ready,
        to_choice_s=final - start,
        receipts_s=audit,
        full_s=perf_counter() - start,
    )
    (out / "cold.json").write_text(json.dumps(durations, indent=2) + "\n")
    print(durations, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--exe", type=Path)
    p.add_argument(
        "--allocations",
        type=Path,
        help="Rust market_allocations with fresh SimC exceptions",
    )
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
