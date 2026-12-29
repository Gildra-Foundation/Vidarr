"""Aggregate independent gain differences without treating purchases as independent."""

import json
from pathlib import Path
from statistics import mean
import sys
import confirm
import intervals
from verify import verify


def summarize(rows, key):
    purchases = [r for r in rows if r["index"]]
    errors = [abs(r["delta_pp"]) for r in purchases]
    print(
        key,
        len(errors),
        "MAE",
        round(mean(errors), 6),
        "max",
        round(max(errors), 6),
        "over_0.2",
        sum(e > 0.2 for e in errors),
        "outside_95",
        sum(r["outside"] for r in purchases),
    )


def cost(directory, file="runs.jsonl"):
    for line in (directory / file).read_text().splitlines():
        t = json.loads(line)
        print(
            directory.name,
            t["mode"],
            t["workers"],
            "wall",
            round(float(t["wall_s"]), 4),
            "CPU",
            round(float(t["user_s"]) + float(t["sys_s"]), 4),
            "RSS",
            round(t["max_rss_kib"] / 1024, 4),
        )


def analyze(pilot, repeat):
    rows = verify(pilot)
    print("decisions", len(rows), "control variants", sum(r["unique"] for r in rows))
    for k in ("top5_purchase", "leader_match", "unresolved", "outside_contenders"):
        print(k, sum(r[k] for r in rows))
    print(
        "largest leader delta pct", round(max(r["abs_leader_gap_pct"] for r in rows), 6)
    )
    summarize(list(intervals.intervals(pilot)), "512/1024")
    deeper = list(confirm.audit(pilot, repeat))
    summarize(deeper, "4096/4096")
    print(
        "agreement with control on both seeds",
        sum(r["leader_a"] and r["leader_b"] and r["leader_control"] for r in deeper),
    )
    cost(pilot)
    merged = pilot.parent / "merged.jsonl"
    if merged.exists():

        def decisions(path):
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            return [
                [t[k] for k in ("mode", "workers", "digest", "resources", "complete")]
                for t in rows
            ]

        if decisions(merged) != decisions(pilot / "runs.jsonl"):
            raise ValueError("integrated results")
        cost(pilot.parent, "merged.jsonl")
    for seed in confirm.SEEDS:
        cost(repeat / str(seed))


if __name__ == "__main__":
    analyze(Path(sys.argv[1]), Path(sys.argv[2]))
