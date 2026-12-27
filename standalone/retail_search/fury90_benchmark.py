"""Measure fresh runs on prepared M82 metadata, including all worker processes."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import time

from .fury90_audit import OFFERS
from .fury_report import write


def measure(folder, name, command):
    import psutil

    peak = 0
    start = time.monotonic()
    with (folder / f"{name}.log").open("x") as f, subprocess.Popen(
        [sys.executable, "-m", *command], stdout=f, stderr=subprocess.STDOUT
    ) as proc:
        parent = psutil.Process(proc.pid)
        while proc.poll() is None:
            try:
                peak = max(
                    peak,
                    sum(
                        p.memory_info().rss
                        for p in (parent, *parent.children(recursive=True))
                    ),
                )
            except psutil.NoSuchProcess:
                pass
            time.sleep(0.25)
        if proc.returncode:
            raise RuntimeError(f"{name} benchmark failed")
    (folder / f"{name}.rss").write_text(f"{time.monotonic()-start} 0 {peak}\n")


def peak(folder, name):
    return max(
        int(line.split()[-1])
        for line in (folder / f"{name}.rss").read_text().splitlines()
    )


def report(folder, output):
    rows = []
    for name in ("reference", "hybrid", "balanced"):
        path = folder / name
        info = json.loads((path / "run.json").read_text())
        if (
            info["offers_sha256"] != OFFERS
            or sha256((path / "offers.jsonl").read_bytes()).hexdigest() != OFFERS
        ):
            raise ValueError("benchmark used another offer pool")
        if name == "balanced":
            for item in (
                "first/rust.jsonl",
                "first/fallback/scores.jsonl",
                "second/rust.jsonl",
                "final/scores.jsonl",
                "choices.jsonl",
            ):
                if (path / item).read_bytes() != (
                    folder / "hybrid" / item
                ).read_bytes():
                    raise ValueError(f"batch change affected {item}")
        prior = 0.0
        rss = peak(folder, name)
        if info["mode"] == "split":
            count, elapsed = (folder / "bare.log").read_text().splitlines()[-1].split()
            if int(count) != 15795:
                raise ValueError("incomplete native placements")
            prior = float(elapsed)
            rss = max(rss, peak(folder, "bare"))
        total = prior + info["total"]
        if not rows:
            native = total
        elif info["workers"] != rows[0]["workers"]:
            raise ValueError("worker count mismatch")
        rows.append(
            dict(
                mode=info["mode"],
                workers=info["workers"],
                placements_s=round(prior, 4),
                prepare_s=round(info["prepare"], 4),
                screen_s=round(info["screen"], 4),
                refine_s=round(info["refine"], 4),
                confirm_s=round(info["confirm"], 4),
                total_s=round(total, 4),
                speedup=round(native / total, 4),
                sampled_tree_rss_bytes=rss,
                refined=info["refined"],
                finalists=info["finalists"],
            )
        )
    write(output, rows)


def run(root, folder, exe, output, workers, split, report_only):
    if not report_only:
        folder.mkdir(parents=True)
        if split:
            measure(
                folder,
                "bare",
                ["retail_search.fury90_reference", root, folder / "bare", str(workers)],
            )
        for name in ("reference", "hybrid", "balanced"):
            args = [
                "retail_search.fury90_picker",
                root,
                folder / name,
                "--workers",
                str(workers),
            ]
            if name == "reference":
                if split:
                    args.extend(["--bare", folder / "bare"])
            else:
                args.extend(["--exe", exe])
                if name == "balanced":
                    args.append("--balance")
            measure(folder, name, args)
    report(folder, output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "exe", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--split", action="store_true")
    p.add_argument("--report-only", action="store_true")
    run(**vars(p.parse_args()))
