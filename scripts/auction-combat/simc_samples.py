"""Check the real deterministic auction protocol against a pinned SimC binary."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time


def measure(binary, profile, n, capture, lean):
    with tempfile.TemporaryDirectory() as work:
        return native_run(binary, profile, n, capture, lean, work)


def native_run(binary, profile, n, capture, lean, work, *, experiment=None, skip=0, seed=None, targets=1):
    report = Path(work)/"result.json"
    trace = Path(work)/"samples"
    trace.unlink(missing_ok=True)
    env = dict(os.environ, GILDRA_SIMC_BATCH_SINGLE_INIT="1")
    for mode in ("SAVE","LOAD","CAPTURE"):
        env.pop("GILDRA_SIMC_"+mode,None)
    if experiment:
        env["GILDRA_SIMC_"+experiment]="1"
    if capture:
        env["GILDRA_SIMC_CAPTURE"] = str(trace)
    args = [str(binary.resolve()), str(profile.resolve()), "threads=1", "profileset_work_threads=0",
            "profileset_init_threads=1", f"iterations={n}", "fixed_time=1", "vary_combat_length=0",
            f"desired_targets={targets}", "max_time=120", "deterministic=1", "calculate_scale_factors=0",
            "report_details=0", "fight_style=Patchwerk", f"json={report},version=2,full_states=0"]
    if seed:
        args.append(f"seed={seed}")
    if lean:
        args += ["buff_uptime_timeline=0", "buff_stack_uptime_timeline=0"]
    start = time.perf_counter()
    subprocess.run(args, cwd=work, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=220)
    elapsed = time.perf_counter()-start
    result = json.loads(report.read_bytes())
    sim = result["sim"]
    stats = sim["statistics"]
    dps = sim["players"][0]["collected_data"]["dps"]
    if sim["options"]["iterations"] != n or sim["options"]["confidence"] != 0.95 or dps["count"] != n-1:
        raise ValueError("Invalid sample count or confidence")
    scores = {"base": (dps["mean"], dps["mean_std_dev"])}
    for row in sim.get("profilesets", {}).get("results", []):
        if row["iterations"] != n or row["name"] in scores:
            raise ValueError("Invalid batch")
        scores[row["name"]] = (row["mean"], row["mean_stddev"])
    for mean, error in scores.values():
        if not (math.isfinite(mean) and math.isfinite(error) and mean > 0 and error >= 0):
            raise ValueError("Incomplete statistics")
    measurements = [result["git_revision"], scores, stats["total_events_processed"]]
    samples = {}
    if capture:
        for line in trace.read_text().splitlines():
            name, index, seed, count, value = line.split()
            rows = samples.setdefault(name, [])
            expected = 0 if not rows else skip+len(rows)
            if int(index) != expected or int(count) != expected:
                raise ValueError("Missing or repeated sample")
            rows.append((int(seed), float.fromhex(value)))
        if samples.keys() != scores.keys() or any(len(group) != n-skip for group in samples.values()):
            raise ValueError("Incomplete trace")
    return measurements, samples, [elapsed, stats["elapsed_cpu_seconds"], stats["init_time_seconds"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("binaries", type=Path, nargs="+")
    parser.add_argument("--rounds", default=1, type=int)
    parser.add_argument("--capture", action="store_true", help="Requires the test-only capture patch")
    parser.add_argument("--lean", action="store_true", help="Disable buff timelines on comparison builds")
    parser.add_argument("--counts", nargs="+", type=int, default=[32, 100, 750])
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Choose at least one pair")
    controls = {}
    prefixes = {}
    for n in sorted(set(args.counts)):
        clocks = [[] for _ in args.binaries]
        for trial in range(args.rounds):
            for i in list(range(len(args.binaries)))[::1 if trial % 2 == 0 else -1]:
                result, samples, times = measure(args.binaries[i], args.profile, n, args.capture, args.lean and i > 0)
                if controls.setdefault(n, result) != result:
                    raise ValueError(f"{n} DPS, error, revision or event mismatch at build {i}")
                for name, rows in samples.items():
                    prefix = prefixes.get(name, [])
                    if rows[:len(prefix)] != prefix:
                        raise ValueError(f"Different warmup, seeds or DPS at {name}, {n}")
                    prefixes[name] = rows
                clocks[i].append(times)
        signature = hashlib.sha256(json.dumps(controls[n], sort_keys=True).encode()).hexdigest()
        print(json.dumps(dict(iterations=n, signature=signature, rows=len(controls[n][1]),
                              events=controls[n][2], captures=len(prefixes),
                              medians=[list(map(statistics.median, zip(*rows))) for rows in clocks])), flush=True)


if __name__ == "__main__":
    main()
