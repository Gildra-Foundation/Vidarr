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

MODES = (("m83", "hybrid"), ("m83-reference", "native"), ("m84", "allocations"))


def execute(root, name, exe, workers, allocations=None):
    import psutil

    cmd = [
        sys.executable,
        "-m",
        "retail_search.fury90_cold",
        root,
        root / name,
        "--workers",
        str(workers),
    ]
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
    original = prepared / ("reference" if mode == "native" else "balanced")
    if sha256((result / "offers.jsonl").read_bytes()).hexdigest() != OFFERS:
        raise ValueError("unexpected market")

    def same(a, b):
        if a.read_bytes() != b.read_bytes():
            raise ValueError(f"{a.name} changed")

    for path in ("market/raw.jsonl", "gems/verified.json"):
        same(cold / "m82" / path, prepared / path)
    base = prepared / "market"
    check = cold / "m82/market"
    if mode == "allocations":
        from .fury90_fast import crosscheck, check_eligible

        check_eligible(base / "eligible.jsonl", check / "eligible.jsonl")
        crosscheck(base / "metadata.jsonl", check / "metadata.jsonl")
    else:
        for path in ("eligible.jsonl", "metadata.jsonl"):
            same(check / path, base / path)
    files = ["offers.jsonl", "final/scores.jsonl", "choices.jsonl"]
    if mode in ("hybrid", "allocations"):
        files.extend(
            ("first/rust.jsonl", "first/fallback/scores.jsonl", "second/rust.jsonl")
        )
    elif mode == "native":
        # The split run interleaves placements and joint outfits differently.
        if read_scores(result / "screen/scores.jsonl") != reference(prepared):
            raise ValueError("cold native scores changed")
        files.append("second/scores.jsonl")
    else:
        raise ValueError("unknown mode")
    for path in files:
        same(result / path, original / path)


def report(root, output):
    rows = []
    for name, mode in MODES:
        folder = root / name
        verify(folder, root / "m82", mode)
        row = json.loads((folder / "cold.json").read_text())
        if (
            row["mode"] != mode
            or (folder / "receipts.csv").read_bytes()
            != (root / "m83/receipts.csv").read_bytes()
        ):
            raise ValueError("incomparable runs")
        rows.append({**row, "tree_rss_bytes": peak(root, name)})
    native = rows[1]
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
    args = p.parse_args()
    if args.exe:
        if not args.allocations:
            p.error("--allocations is required to launch all three runs")
        for name, mode in MODES:
            execute(
                args.root,
                name,
                args.exe if mode != "native" else None,
                args.workers,
                args.allocations if mode == "allocations" else None,
            )
    report(args.root, args.output)
