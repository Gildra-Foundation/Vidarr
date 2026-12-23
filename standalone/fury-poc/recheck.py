"""Recheck the three saved base builds against independent SimC samples."""

import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from offline import load, resolve, arguments
from trials import cases, opts

sim, src, rust, *flags = sys.argv[1:]
if flags not in ([], ["--cached"]):
    raise ValueError(flags)
cache = load() if flags else None
prefix = "revised" if flags else "linked"
profiles = dict(cases())
saved = json.loads(Path("inputs/stats.json").read_text())


def measure(pair):
    i, name = pair
    key = name + "-base"
    data = profiles[key]
    if cache is None:
        from profiles import compile_profile

        build = compile_profile(sim, key, data)
    else:
        build = resolve(cache, data)
    tree, v, _ = build
    if v != saved[key]:
        raise ValueError(f"{name}: starting stats changed")
    sim_seed, rust_seed = 295710 + i, 1095710 + i
    if flags:
        sim_seed += 100000
        rust_seed += 100000
    result = subprocess.check_output(
        [rust, "100000", str(rust_seed), *arguments(build)], text=True
    )
    actions = {
        line.split()[0]: [float(line.split()[1]), float(line.split()[2])]
        for line in result.splitlines()[:-1]
        if not line.startswith("Enrage ")
    }
    has_slayer = all(
        actions.get(k, [0.0])[0] > 0.0
        for k in ("SlayersStrike", "Bladestorm", "ReapTheStorm")
    )
    has_thane = actions.get("Lightning", [0.0])[0] > 0.0
    if has_slayer != (tree == "slayer") or has_thane != (tree == "thane"):
        raise ValueError(f"{name}: wrong Rust actions")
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
    if slayer != has_slayer:
        raise ValueError(f"{name}: unexpected hero tree")
    diff = prediction - ref["mean"]
    ci = math.hypot(1.96 * ref["mean_std_dev"], rust_ci)
    return dict(
        profile=name,
        level=p["level"],
        simc_tree="Slayer" if slayer else "Mountain Thane",
        rust_tree="Slayer" if has_slayer else "Mountain Thane",
        simc_seed=sim_seed,
        rust_seed=rust_seed,
        simc_dps=round(ref["mean"], 3),
        rust_dps=round(prediction, 3),
        delta=round(diff, 3),
        delta_ci95_halfwidth=round(ci, 3),
        error_pct=round(100 * diff / ref["mean"], 4),
    ), dict(
        profile=name,
        inputs=arguments(build),
        rust=actions,
        simc={
            a["name"]: [a["num_executes"]["mean"], a["compound_amount"] / 300]
            for a in p["stats"]
            if a.get("compound_amount", 0) > 0
        },
    )


with ThreadPoolExecutor(3) as pool:
    rows, details = zip(*pool.map(measure, enumerate(["Elkardia", "MID1", "MID2"])))
Path(f"{prefix}_actions.json").write_text(json.dumps(details, indent=2) + "\n")
with Path(f"{prefix}.csv").open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
