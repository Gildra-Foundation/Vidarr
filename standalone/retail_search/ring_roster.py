"""Reproduce the ring-lot cohort without replacing failed or missing profiles."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from .ring_lots import run, ROOT


def roster(binary, profiles, output):
    market = json.loads((ROOT / "ring_lots.json").read_bytes())
    # Freeze the cohort before launching any measurement.
    jobs = {}
    for tier in ("MID1", "MID2"):
        data = json.loads((ROOT / f"market_{tier}.json").read_bytes())
        for spec, row in data["results"].items():
            if row["status"] == "measured":
                jobs[int(spec)] = (profiles / tier / row["profile"], row["sha256"])
    for path, expected in jobs.values():
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Different profile: {path.name}")
    output.mkdir()

    def process(spec):
        path, _ = jobs[spec]
        report = run(binary, path, spec, market, 100, 410000000 + spec * 1000)
        (output / f"{spec}.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n"
        )
        return spec, len(report["screen"])

    with ThreadPoolExecutor(max_workers=3) as pool:
        for spec, count in pool.map(process, jobs):
            print(spec, count, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("binary", "profiles", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    roster(args.binary, args.profiles, args.output)
