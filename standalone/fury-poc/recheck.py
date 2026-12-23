"""Recheck the three saved base builds against independent SimC samples."""

import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from snapshot import snapshot
from trials import cases, opts

sim, src, rust = sys.argv[1:]
profiles = dict(cases())
saved = json.loads(Path("inputs/stats.json").read_text())


def measure(pair):
    i, name = pair
    key = name + "-base"
    data = profiles[key]
    v = snapshot(key, data)
    if v != saved[key]:
        raise ValueError(f"{name}: starting stats changed")
    sim_seed, rust_seed = 185710 + i, 985710 + i
    result = subprocess.check_output(
        [rust, "100000", str(rust_seed), *map(str, v)], text=True
    )
    last = result.splitlines()[-1].split()
    prediction, rust_ci = float(last[1]), float(last[3])
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "base.simc"
        path.write_text(data)
        report = path.with_suffix(".json")
        output = subprocess.run(
            [
                sim,
                str(path),
                *opts,
                "iterations=10001",
                f"seed={sim_seed}",
                f"json={report},version=2",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        if "18428cd" not in output.stdout:
            raise ValueError("Expected SimC 18428cd")
        p = json.loads(report.read_text())["sim"]["players"][0]
    ref = p["collected_data"]["dps"]
    if ref["count"] != 10000:
        raise ValueError(ref["count"])
    slayer = any(a["name"] == "slayers_strike" for a in p["stats"])
    if slayer != name.startswith("MID"):
        raise ValueError(f"{name}: unexpected hero tree")
    diff = prediction - ref["mean"]
    ci = math.hypot(1.96 * ref["mean_std_dev"], rust_ci)
    return dict(
        profile=name,
        level=p["level"],
        simc_tree="Slayer" if slayer else "Mountain Thane",
        rust_tree="Mountain Thane",
        simc_seed=sim_seed,
        rust_seed=rust_seed,
        simc_dps=round(ref["mean"], 3),
        rust_dps=round(prediction, 3),
        delta=round(diff, 3),
        delta_ci95_halfwidth=round(ci, 3),
        error_pct=round(100 * diff / ref["mean"], 4),
    )


with ThreadPoolExecutor(3) as pool:
    rows = list(pool.map(measure, enumerate(["Elkardia", "MID1", "MID2"])))
with Path("recheck.csv").open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
