"""One-thread wall time from process start through exit, independent RNG streams."""

import json, tempfile, subprocess, sys, time, statistics, math
from pathlib import Path

sim, rust = sys.argv[1:3]


def timed(cmd):
    start = time.perf_counter()
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return result.stdout, (time.perf_counter() - start) * 1000


rows = []
for j in range(5):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "profile.json"
        cmd = [
            sim,
            "hero.simc",
            "iterations=1001",
            "threads=1",
            "seed=" + str(40201 + j),
            "fixed_time=1",
            "max_time=300",
            "vary_combat_length=0",
            "optimal_raid=0",
            "fight_style=Patchwerk",
            "potion=disabled",
            "flask=disabled",
            "food=disabled",
            "augmentation=disabled",
            "temporary_enchant=disabled",
            f"json={path},version=2",
        ]
        _, ref_ms = timed(cmd)
        p = json.loads(path.read_text())["sim"]["players"][0]
        ref = p["collected_data"]["dps"]
        assert ref["count"] == 1000
        result, ms = timed([rust, "1000", str(90201 + j)])
        last = result.splitlines()[-1].split()
        rows.append(
            dict(
                simc_seed=40201 + j,
                rust_seed=90201 + j,
                simc=ref["mean"],
                rust=float(last[1]),
                simc_ci95=1.96 * ref["mean_std_dev"],
                rust_ci95=float(last[3]),
                simc_ms=ref_ms,
                rust_ms=ms,
                kernel_ms=float(last[5]),
                error_pct=100 * (float(last[1]) / ref["mean"] - 1),
            )
        )
        print(rows[-1], flush=True)
summary = {
    k: statistics.median(r[k] for r in rows)
    for k in ["simc_ms", "rust_ms", "kernel_ms"]
}
for k in ("simc", "rust"):
    summary[k] = statistics.mean(r[k] for r in rows)
    summary[k + "_ci95"] = math.sqrt(sum(r[k + "_ci95"] ** 2 for r in rows)) / len(rows)
summary["error_pct"] = 100 * (summary["rust"] / summary["simc"] - 1)
summary["speedup"] = summary["simc_ms"] / summary["rust_ms"]
print(summary)
Path("benchmark.json").write_text(
    json.dumps(dict(summary=summary, runs=rows), indent=2) + "\n"
)
