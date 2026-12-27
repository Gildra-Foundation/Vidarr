"""Measure raw snapshot paths and require identical decisions to prepared M82."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time

from .fury90_audit import OFFERS, read_scores, reference
from .fury90_benchmark import peak
from .fury_report import write

RECEIPTS = "02f1ee62c74b40d90308c37a7098548dd675ed06c70b98b0057cd16136849417"
NATIVE = ("native", "session-native", "parallel-native")
MODES = (("m83", "hybrid"), ("m83-reference", "native"), ("m84", "allocations"))


SESSION_MODES = (
    ("m85-reference", "session-native"),
    ("m85", "session"),
    ("m88", "parallel"),
)
PARALLEL_MODES = (("m88-reference", "parallel-native"), ("m88", "parallel"))


def execute(
    root,
    name,
    exe,
    workers,
    allocations=None,
    *,
    session=False,
    parallel=False,
    pairs=None,
    passive=False,
    planner=None,
    incoming=False,
    hunt=False,
    expected=False,
    refinement=200,
):
    import psutil

    cmd = [
        sys.executable,
        "-m",
        "retail_search.fury90_session" if session else "retail_search.fury90_cold",
        root,
        root / name,
        "--workers",
        str(workers),
    ]
    if planner:
        cmd.extend(["--planner", planner])
    if expected:
        cmd.append("--expected")
    if hunt:
        cmd.append("--hunt")
    if incoming:
        cmd.append("--incoming")
    if refinement != 200:
        cmd.extend(["--refinement", str(refinement)])
    if passive:
        if not (pairs and exe):
            raise ValueError("passive checks require a fresh joint hybrid")
        cmd.append("--passive")
    if pairs:
        if not session:
            raise ValueError("auction session required")
        cmd.extend(["--pairs", pairs])
    if parallel:
        cmd.append("--parallel")
    if exe:
        cmd.extend(["--exe", exe])
    if allocations:
        cmd.extend(["--allocations", allocations])
    with (root / f"{name}.rss").open("x") as rss, (root / f"{name}.log").open(
        "x"
    ) as log, subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT) as proc:
        parent = psutil.Process(proc.pid)
        maximum = 0
        while proc.poll() is None:
            try:
                kids = parent.children(recursive=True)
                memory = sum(p.memory_info().rss for p in (parent, *kids))
                if memory > maximum:
                    maximum = memory
                    print(
                        time.time() - parent.create_time(),
                        len(kids),
                        maximum,
                        file=rss,
                        flush=True,
                    )
            except psutil.NoSuchProcess:
                pass
            time.sleep(0.25)
        if proc.returncode:
            raise RuntimeError(f"failed pipeline: see {log.name}")


def verify(cold, prepared, mode):
    result = cold / "picker"
    native = mode in NATIVE
    original = prepared / ("reference" if native else "balanced")
    if sha256((result / "offers.jsonl").read_bytes()).hexdigest() != OFFERS:
        raise ValueError("unexpected market")

    def same(a, b):
        if a.read_bytes() != b.read_bytes():
            raise ValueError(f"{a.name} changed")

    for path in ("market/raw.jsonl", "gems/verified.json"):
        same(cold / "m82" / path, prepared / path)
    base = prepared / "market"
    check = cold / "m82/market"
    if mode in (
        "allocations",
        "session",
        "session-native",
        "parallel",
        "parallel-native",
    ):
        from .fury90_fast import crosscheck, check_eligible

        check_eligible(base / "eligible.jsonl", check / "eligible.jsonl")
        crosscheck(base / "metadata.jsonl", check / "metadata.jsonl")
    else:
        for path in ("eligible.jsonl", "metadata.jsonl"):
            same(check / path, base / path)
    files = ["offers.jsonl", "final/scores.jsonl", "choices.jsonl"]
    if mode in ("hybrid", "allocations", "session", "parallel"):
        files.extend(
            ("first/rust.jsonl", "first/fallback/scores.jsonl", "second/rust.jsonl")
        )
    elif native:
        # The split run interleaves placements and joint outfits differently.
        if read_scores(result / "screen/scores.jsonl") != reference(prepared):
            raise ValueError("cold native scores changed")
        files.append("second/scores.jsonl")
    else:
        raise ValueError("unknown mode")
    for path in files:
        same(result / path, original / path)


def report(root, output, modes=MODES):
    rows = []
    for name, mode in modes:
        folder = root / name
        verify(folder, root / "m82", mode)
        row = json.loads((folder / "cold.json").read_text())
        if (
            row["mode"] != mode
            or sha256((folder / "receipts.csv").read_bytes()).hexdigest() != RECEIPTS
        ):
            raise ValueError("incomparable runs")
        rows.append({**row, "tree_rss_bytes": peak(root, name)})
    (native,) = [row for row in rows if row["mode"] in NATIVE]
    if any(v["workers"] != native["workers"] for v in rows):
        raise ValueError("different worker counts")
    for row in rows:
        for metric in ("combat_search_s", "to_choice_s", "full_s"):
            row[metric[:-2] + "_speedup"] = native[metric] / row[metric]
    write(
        output,
        [
            {k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()}
            for row in rows
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument(
        "--exe", type=Path, help="launch both in fresh directories before reporting"
    )
    p.add_argument(
        "--allocations",
        type=Path,
        help="Rust market_allocations example for the M84 run",
    )
    mode_group = p.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--session",
        action="store_true",
        help="M85 single intake with identical fresh metadata on both paths",
    )
    mode_group.add_argument(
        "--parallel", action="store_true", help="M88 on both native and hybrid paths"
    )
    args = p.parse_args()
    modes = (
        PARALLEL_MODES if args.parallel else SESSION_MODES if args.session else MODES
    )
    session = args.session or args.parallel
    if args.exe:
        if not args.allocations:
            p.error("--allocations is required to launch fresh runs")
        for name, mode in modes:
            execute(
                args.root,
                name,
                None if mode in NATIVE else args.exe,
                args.workers,
                args.allocations if session or mode == "allocations" else None,
                session=session,
                parallel=mode.startswith("parallel"),
            )
    report(args.root, args.output, modes)
