"""One physical auction intake, fresh item resolution and uncached combat."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import selectors
import subprocess
from time import perf_counter

from .fury90_fast import ownership, probe
from .fury90_gems_probe import WEB, run as gems
from .fury90_picker import run as pick
from .fury_build import Native


def exchange(proc, stage, timeout=180):
    if stage != "intake":
        print(stage, file=proc.stdin, flush=True)
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        if not selector.select(timeout):
            raise TimeoutError(f"auction session stalled at {stage}")
    answer = proc.stdout.readline()
    if answer != stage + "\n":
        raise RuntimeError(f"expected auction stage {stage}, received {answer!r}")


@contextmanager
def auctions(out):
    command = [
        "node",
        "--experimental-transform-types",
        "--no-warnings",
        "--import",
        "./tests/auction/resolve.mjs",
        "scripts/session-auction-fury90.mjs",
        out,
    ]
    with subprocess.Popen(
        command, text=True, cwd=WEB, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        try:
            exchange(proc, "intake")
            yield proc
            proc.stdin.close()
            if proc.wait(timeout=30):
                raise RuntimeError("auction session failed")
        finally:
            if proc.poll() is None:
                proc.kill()


def run(root, out, allocations, exe=None, workers=6):
    if workers < 2:
        raise ValueError("two or more workers required")
    start = perf_counter()
    out.mkdir(parents=True)
    target = Native.ENCHANTS.executable(out)
    target.parent.mkdir(parents=True)
    target.symlink_to(Native.ENCHANTS.executable(root).resolve(strict=True))
    market = out / "m82/market"
    market.mkdir(parents=True)
    durations = dict(mode="session" if exe else "session-native", workers=workers)

    def stage(key, task, *args, **kwargs):
        t = perf_counter()
        task(*args, **kwargs)
        durations[key] = perf_counter() - t
        print(key, durations[key], flush=True)

    with auctions(out) as proc:
        durations["read_s"] = perf_counter() - start
        print("read_s", durations["read_s"], flush=True)

        def fetch(folder):
            exchange(proc, "catalog")
            return (folder / "catalog.json").read_bytes()

        with ThreadPoolExecutor(max_workers=1) as pool:
            jewelry = pool.submit(
                stage,
                "jewelry_parallel_s",
                gems,
                out,
                out / "gem-coverage.csv",
                fetch_catalog=fetch,
            )
            stage("stats_s", probe, root, market, workers - 1, allocations)
            stage("diagnostics_s", ownership, market)
            jewelry.result()
        stage("select_s", exchange, proc, "select")
        durations["preparation_s"] = perf_counter() - start
        stage(
            "combat_search_s",
            pick,
            out,
            out / "picker",
            exe,
            workers,
            None,
            balance=bool(exe),
        )
        durations["to_choice_s"] = perf_counter() - start
        stage("receipts_s", exchange, proc, "verify")
    durations["full_s"] = perf_counter() - start
    (out / "cold.json").write_text(json.dumps(durations, indent=2) + "\n")
    print(durations, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--allocations", type=Path, required=True)
    p.add_argument("--exe", type=Path, help="Rust hybrid, omit for all-native combat")
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
