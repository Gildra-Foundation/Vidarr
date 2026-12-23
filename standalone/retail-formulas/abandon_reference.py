"""Regenerate independent per-source reference samples for the extended APL."""

from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

# seconds, extra raw ratings replacing the gear totals for all four secondaries.
# For the unmodified probe mastery is already overridden to zero.
CASES = [
    (60, None),
    (180, None),
    (300, None),
    (180, 100),
    (180, 250),
    (180, 400),
    (180, 550),
]
SOURCES = [
    "bloodthirst",
    "bloodbath",
    "raging_blow_mh",
    "raging_blow_oh",
    "crushing_blow_mh",
    "crushing_blow_oh",
    "bloodbath_dot",
]


def sample(sim, number, seconds, rating):
    seed = 72930 + number
    args = (
        []
        if rating is None
        else [
            f"gear_{name}_rating={rating}"
            for name in ["crit", "haste", "mastery", "versatility"]
        ]
    )
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "sample.json"
        subprocess.run(
            [
                sim,
                "tests/probe.simc",
                "debug=0",
                "iterations=10001",
                f"seed={seed}",
                f"max_time={seconds}",
                *args,
                f"json2={path}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        p = json.loads(path.read_text())["sim"]["players"][0]
    d = p["collected_data"]["dps"]
    if d["count"] != 10000:
        raise ValueError(d["count"])
    buffs = {b["name"]: b["uptime"] for b in p["buffs"]}

    def flatten(stats):
        for s in stats:
            yield s
            yield from flatten(s.get("children", []))

    sources = {s["name"]: s for s in flatten(p["stats"])}
    row = dict(
        seconds=seconds,
        rating=rating if rating is not None else "base",
        seed=seed,
        n=d["count"],
        dps=d["mean"],
        se=d["mean_std_dev"],
        enrage=buffs["enrage"],
        recklessness=buffs["recklessness"],
    )
    for name in SOURCES:
        stat = sources[name]
        results = stat["tick_results" if name == "bloodbath_dot" else "direct_results"]
        row[name] = stat["actual_amount"]["mean"] / seconds
        row[name + "_count"] = sum(r["count"]["mean"] for r in results.values())
        row[name + "_crits"] = results["crit"]["count"]["mean"]
    return {k: (f"{v:.8f}" if isinstance(v, float) else v) for k, v in row.items()}


if __name__ == "__main__":
    sim = sys.argv[1]
    banner = subprocess.check_output([sim, "spell_query=spell.id=1719@90"], text=True)
    if "12.1.0.69587 Live" not in banner or "18428cd" not in banner:
        raise ValueError("Wrong SimC build")
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda p: sample(sim, p[0], *p[1]), enumerate(CASES)))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
