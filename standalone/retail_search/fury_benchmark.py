"""Fresh one-swap screening and standalone finalist timings for the M69 snapshot.

Run from standalone. The reference does not read Rust scores. Both modes use
the same physical offers, 20 screening iterations and 750 per unique finalist.
These are stage benchmarks on prepared data, not full gear search timings.
"""

import argparse
import json
from pathlib import Path
from .fury_build import Native
import subprocess
import sys
import time

from .fury_picker import decisions, main as pick
from .fury_screen import run as screen, offers
from .fury_confirm import run as confirm
from .fury_combinations import singletons
from .fury_verify import results


def reference(root, out, workers, version=Native.DROPS):
    start = time.monotonic()
    jobs = list(offers(root / "m49/catalog", root / "m62/staged/rust.jsonl"))
    screen(
        version.executable(root),
        root / "m52/actors/fury-warrior",
        out / "screen",
        ([s] for s, _ in jobs),
        20,
        207121,
        workers,
        version=version,
    )
    native = results(out / "screen")
    if set(native) != {(s,) for s, _ in jobs}:
        raise ValueError("incomplete SimC screen")
    with (out / "rank.jsonl").open("w") as f:
        for cmd, row in jobs:
            dps, base, _ = native[(cmd,)]
            print(json.dumps([cmd, row, dps, base]), file=f)
    groups = singletons(out / "rank.jsonl")
    if len(groups) != 7 or any(
        len({r["parts"][0][0] for r in rows}) != 16 for rows in groups.values()
    ):
        raise ValueError("missing realm or slot")
    ready = time.monotonic()
    confirm(
        root,
        out,
        750,
        workers,
        181003,
        commands=[r["commands"] for rows in groups.values() for r in rows[:5]],
        version=version,
    )
    with (out / "confirm.jsonl").open() as f:
        report = list(decisions(groups, list(map(json.loads, f))))
    (out / "decisions.json").write_text(json.dumps(report, indent=2) + "\n")
    print("ranking_s", ready - start, "total_s", time.monotonic() - start)


def measure(mode, root, out, exe, workers, *, native_raid=False, initial=10):
    import psutil

    start = time.monotonic()
    peak = 0
    with (out / f"{mode}.log").open("x") as f, subprocess.Popen(
        [
            sys.executable,
            "-m",
            "retail_search.fury_benchmark",
            str(root),
            str(out / mode),
            str(exe),
            "--mode",
            mode,
            "--workers",
            str(workers),
            *(["--initial", str(initial)] if mode == "adaptive" else []),
            *(["--native-raid"] if native_raid else []),
        ],
        stdout=f,
    ) as proc:
        parent = psutil.Process(proc.pid)
        while proc.poll() is None:
            rss = 0
            try:
                for p in (parent, *parent.children(recursive=True)):
                    try:
                        rss += p.memory_info().rss
                    except psutil.NoSuchProcess:
                        pass
            except psutil.NoSuchProcess:
                pass
            peak = max(peak, rss)
            time.sleep(0.05)
        if proc.returncode:
            raise RuntimeError(f"{mode} benchmark failed")
    return dict(
        mode=mode,
        workers=workers,
        wall_s=time.monotonic() - start,
        sampled_tree_rss_bytes=peak,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "out", "exe"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--initial", type=int, default=10)
    p.add_argument("--native-raid", action="store_true")
    p.add_argument("--mode", choices=["hybrid", "native", "guarded", "adaptive"])
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    if a.mode in ("guarded", "adaptive"):
        pick(
            a.root,
            a.out,
            a.exe,
            a.workers,
            adaptive=a.initial if a.mode == "adaptive" else None,
        )
    elif a.mode == "hybrid":
        pick(a.root, a.out, a.exe, a.workers, m69=not a.native_raid, m76=a.native_raid)
    elif a.mode == "native":
        reference(
            a.root, a.out, a.workers, Native.ENCHANTS if a.native_raid else Native.DROPS
        )
    else:
        with (a.out / "times.jsonl").open("x") as f:
            for mode in ("hybrid", "native"):
                row = measure(
                    mode, a.root, a.out, a.exe, a.workers, native_raid=a.native_raid
                )
                print(json.dumps(row), file=f, flush=True)
