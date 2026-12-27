"""One physical auction intake, fresh item resolution and uncached combat."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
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
def auctions(out, parallel=0):
    command = [
        "node",
        "--experimental-transform-types",
        "--no-warnings",
        "--import",
        "./tests/auction/resolve.mjs",
        "scripts/session-auction-fury90.mjs",
        out,
    ]
    if parallel:
        command.extend(["--parallel", str(parallel)])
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


def run(
    root,
    out,
    allocations,
    exe=None,
    workers=6,
    parallel=False,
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
            "use slayer_expected for both scoring and planning with incoming, passive and Hunt"
        )
    if hunt and not (passive and pairs and exe):
        raise ValueError("Hunt requires a joint hybrid with passive checks")
    if (planner and not pairs) or (incoming and not planner):
        raise ValueError("host pricing requires a joint search and a basket planner")
    if refinement not in (200, 1000) or (refinement != 200 and not (exe and pairs)):
        raise ValueError("extended refinement requires the joint hybrid path")
    if passive and not (exe and pairs):
        raise ValueError("passive checks require the joint hybrid path")
    if workers < 2:
        raise ValueError("two or more workers required")
    start = perf_counter()
    out.mkdir(parents=True)
    target = Native.ENCHANTS.executable(out)
    target.parent.mkdir(parents=True)
    target.symlink_to(Native.ENCHANTS.executable(root).resolve(strict=True))
    market = out / "m82/market"
    market.mkdir(parents=True)
    label = "joint" if pairs else "parallel" if parallel else "session"
    if passive:
        label = "joint-passive"
    if planner:
        label += "-mixed" if incoming else "-baskets"
    if hunt:
        label += "-hunt"
    if expected:
        label += "-formula"
    durations = dict(mode=label if exe else label + "-native", workers=workers)

    def stage(key, task, *args, **kwargs):
        t = perf_counter()
        task(*args, **kwargs)
        durations[key] = perf_counter() - t
        print(key, durations[key], flush=True)

    with auctions(out, min(4, workers) if parallel else 0) as proc:
        durations["read_s"] = perf_counter() - start
        print("read_s", durations["read_s"], flush=True)

        def fetch(folder):
            exchange(proc, "catalog")
            return (folder / "catalog.json").read_bytes()

        # Each probe runs one single-threaded SimC process per page. When
        # parallel, both streams share a queue instead of reserving idle slots.
        executor = (
            ThreadPoolExecutor(max_workers=workers) if parallel else nullcontext()
        )
        with executor as pages, ThreadPoolExecutor(max_workers=1) as pool:
            jewelry = pool.submit(
                stage,
                "jewelry_parallel_s",
                gems,
                out,
                out / "gem-coverage.csv",
                fetch_catalog=fetch,
                map_pages=pages.map if parallel else map,
            )
            stage(
                "stats_s", probe, root, market, workers - 1, allocations, executor=pages
            )
            stage("diagnostics_s", ownership, market)
            jewelry.result()
        stage("select_s", exchange, proc, "select-incoming" if incoming else "select")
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
            overlap=parallel,
            pairs=pairs,
            passive=passive,
            refinement=refinement,
            planner=planner,
            incoming=incoming,
            hunt=hunt,
            expected=expected,
        )
        durations["to_choice_s"] = perf_counter() - start
        stage("receipts_s", exchange, proc, "verify-incoming" if incoming else "verify")
        if incoming:
            from .fury90_enhanced_search import check_receipts

            stage("incoming_check_s", check_receipts, out)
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
    p.add_argument(
        "--parallel",
        action="store_true",
        help="overlap independent snapshots, native probes and finalists",
    )
    p.add_argument(
        "--pairs", type=Path, help="gear_pairs executable for an expanded joint search"
    )
    p.add_argument(
        "--passive",
        action="store_true",
        help="verify inactive set and spell links before opting into Rust combat",
    )
    p.add_argument(
        "--refinement",
        type=int,
        choices=(200, 1000),
        default=200,
        help="fights on each top-16 joint hybrid command before native confirmation",
    )
    p.add_argument(
        "--planner",
        type=Path,
        help="use fresh Rust stat probes to propose jewelry before combat scoring",
    )
    p.add_argument(
        "--incoming",
        action="store_true",
        help="also optimize upgrades on purchased jewelry",
    )
    p.add_argument(
        "--hunt",
        action="store_true",
        help="use verified Hunt inputs with a compatible combat binary",
    )
    p.add_argument(
        "--expected",
        action="store_true",
        help="use direct expected DPS without simulating supported outfits",
    )
    run(**vars(p.parse_args()))
