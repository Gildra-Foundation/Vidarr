"""Measure both raw snapshot paths and require identical decisions to prepared M82."""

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

MODES = (("m83", "balanced"), ("m83-reference", "reference"))


def execute(root, name, exe, workers):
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
    original = prepared / mode
    if sha256((result / "offers.jsonl").read_bytes()).hexdigest() != OFFERS:
        raise ValueError("unexpected market")

    def same(a, b):
        if a.read_bytes() != b.read_bytes():
            raise ValueError(f"{a.name} changed")

    for path in (
        "market/raw.jsonl",
        "market/eligible.jsonl",
        "market/metadata.jsonl",
        "gems/verified.json",
    ):
        same(cold / "m82" / path, prepared / path)
    files = ["offers.jsonl", "final/scores.jsonl", "choices.jsonl"]
    if mode == "balanced":
        files.extend(
            ("first/rust.jsonl", "first/fallback/scores.jsonl", "second/rust.jsonl")
        )
    elif mode == "reference":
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
        rows.append({**row, "tree_rss_bytes": peak(root, name)})
    hybrid, native = rows
    if (
        hybrid["mode"] != "hybrid"
        or native["mode"] != "native"
        or hybrid["workers"] != native["workers"]
        or (root / "m83/receipts.csv").read_bytes()
        != (root / "m83-reference/receipts.csv").read_bytes()
    ):
        raise ValueError("incomparable runs")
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
    args = p.parse_args()
    if args.exe:
        for name, mode in MODES:
            execute(
                args.root, name, args.exe if mode == "balanced" else None, args.workers
            )
    report(args.root, args.output)
