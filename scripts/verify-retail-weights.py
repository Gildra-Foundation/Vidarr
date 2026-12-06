"""Exercise the pinned Gildra SimC binary. Run from the repository root.

python3 scripts/verify-retail-weights.py /path/to/simc /path/to/simc-source/profiles /new/output
The output is consumed by tests/auction/completion/retail-weights.test.mjs.
Uses synthetic stat changes on complete reference profiles, never a live auction.
"""
import concurrent.futures
import itertools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

binary, profiles, output = (Path(arg).resolve() for arg in sys.argv[1:])
output.mkdir(parents=True, exist_ok=False)
revision = "18428cd"


def check_curve():
    # Live curve 21024 for build 12.1.0.69587, before class-specific conversion.
    # Cross every interior knot by one rating point on both sides.
    points = [(0, 0), (30, 30), (40, 39), (50, 47), (60, 54), (80, 66), (100, 76), (200, 126)]
    divisors = dict(crit=46, haste=44, mastery=46, versatility=54)

    def expected(x):
        for (a, b), (c, d) in zip(points, points[1:]):
            if a <= x <= c:
                return b + (x - a) * (d - b) / (c - a)
        raise ValueError(x)

    def snapshot(adjustments):
        report = output / "curve.report"
        args = [binary, "mage=test", "spec=fire", "race=undead", "level=90", "role=spell",
                "optimal_raid=0", "actions=snapshot_stats", "actions+=/fireball", "enchant_intellect=500",
                "iterations=3", "threads=1", "max_time=10", "fixed_time=1", "report_details=0", "json=" + str(report)]
        args.extend(f"enchant_{key}_rating={amount}" for key, amount in adjustments.items())
        subprocess.run(args, check=True, stdout=subprocess.DEVNULL)
        data = json.loads(report.read_text())
        assert data["git_revision"] == revision
        return data["sim"]["players"][0]["collected_data"]["buffed_stats"]["stats"]

    base = snapshot({})
    for knot, _ in points[1:-1]:
        for offset in (-1, 0, 1):
            stats = snapshot({k: knot * div + offset - int(base.get(k + "_rating", 0)) for k, div in divisors.items()})
            for key, div in divisors.items():
                rating = stats[key + "_rating"]
                assert rating == knot * div + offset
                # Fire mastery converts points into a spec-specific percentage.
                value = expected(rating / div) * (0.00483 if key == "mastery" else 0.01)
                if key in ("mastery", "crit"):
                    value += base[key + "_pct"]
                assert abs(stats[key + "_pct"] - value) < 1e-6, (key, rating, stats[key + "_pct"], value)
    print("72 native rating checks passed", flush=True)


def benchmark(row):
    slug, cls, spec, role, filename = row
    source = profiles / "MID2" / filename if filename else profiles / "MID1" / f"MID1_{cls.title()}_{spec.title()}.simc"
    actor = output / (slug + ".simc")
    actor.write_text("\n".join(line for line in source.read_text().splitlines() if not line.startswith("actions")) + "\n")
    primary = "intellect" if role == "spell" else "strength" if cls in ("deathknight", "warrior", "paladin") else "agility"
    axes = [primary, "crit_rating", "haste_rating", "mastery_rating", "versatility_rating"]

    def run(name, variants, targets=1):
        report = output / (slug + name + ".report")
        args = [binary, actor, "iterations=100", "threads=1", "deterministic=1", "max_time=60", f"desired_targets={targets}",
                "fixed_time=1", "vary_combat_length=0", "report_details=0", "profileset_work_threads=0",
                "profileset_init_threads=1", "json=" + str(report)]
        for i, variant in enumerate(variants, 1):
            args.extend(f"profileset.c{i}+=enchant_{k}={n}" for k, n in zip(axes, variant) if n)
            if targets > 1:
                if not any(variant):
                    args.append(f"profileset.c{i}+=enchant_crit_rating=0")
                args.append(f"profileset.c{i}+=iterations=32")
        start = time.monotonic()
        with (output / (slug + ".log")).open("a") as log:
            subprocess.run(args, stdout=log, stderr=log, check=True, env={**os.environ, "GILDRA_SIMC_BATCH_SINGLE_INIT": "1"})
        elapsed = time.monotonic() - start
        data = json.loads(report.read_text())
        assert data["git_revision"] == revision
        sim = data["sim"]
        results = sim.get("profilesets", {}).get("results", [])
        assert all(r["iterations"] == (32 if targets > 1 else 100) for r in results)
        rows = {r["name"]: r["mean"] for r in results}
        scores = [rows[f"c{i}"] for i in range(1, len(variants) + 1)]
        return elapsed, sim["players"][0]["collected_data"]["dps"]["mean"], scores

    # Separate holdout at half the calibration distance. Every secondary pair
    # appears both on one item and split across two slots in the TS replay.
    pairs = list(itertools.combinations(range(1, 5), 2))
    pair_rows = [[step if i in pair else 0 for i in range(5)]
                 for step in (150, 75) for pair in pairs]
    singles = [[n if i == j else 0 for j in range(5)] for i in range(5) for n in [-150, 150]]
    if os.environ.get("GILDRA_AOE_ONLY") == "1":
        # Match the worker's short profilesets and leave the main actor at 100.
        elapsed, base, values = run("aoe", [[0]*5] + singles + pair_rows, targets=5)
        assert base > 0 and all(v > 0 for v in values)
        (output / (slug + ".aoe.json")).write_text(json.dumps(dict(
            slug=slug, axes=axes, probes=[elapsed, values[0], values[1:11]],
            combined=[elapsed, values[0], values[11:]])))
        print(slug, round(elapsed, 2), flush=True)
        return
    combined = run("combined", pair_rows)
    if os.environ.get("GILDRA_PAIR_ONLY") == "1":
        (output / (slug + ".pairs.json")).write_text(json.dumps(combined))
        print(slug, flush=True)
        return
    empty = run("plain", [])
    probes = run("probes", singles)
    choices = [[25, 80, -40, 0, 0], [25, -40, 80, 0, 0], [25, 0, 0, 80, -40],
               [25, 0, 0, -40, 80], [25, 60, 0, -20, 0], [25, 0, 60, 0, -20]]
    combos = list(itertools.product(*[[[0] * 5] + choices[i:i+2] for i in range(0, 6, 2)]))[1:]
    full = run("full", [list(map(sum, zip(*c))) for c in combos])
    assert empty[1] == probes[1] == full[1] == combined[1]
    result = dict(slug=slug, file=source.name, axes=axes, empty=empty, probes=probes, choices=choices, full=full, combined=combined)
    (output / (slug + ".json")).write_text(json.dumps(result))
    print(slug, round(probes[0], 2), flush=True)


check_curve()
if os.environ.get("GILDRA_CURVE_ONLY") != "1":
    specs = re.findall(r'"([\w-]+)":\s*\{"(\w+)", "(\w+)", "\w+", "(attack|spell)", "(.*?)"\}',
                       Path("backend/internal/rotationlab/specs.go").read_text())
    dps = [row for row in specs if row[0] != "augmentation-evoker"]
    assert len(dps) == 26
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        list(pool.map(benchmark, dps))
