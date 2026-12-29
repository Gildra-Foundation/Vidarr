"""Measure complete fresh processes and reject any per-job difference."""

import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "party-market"
sys.path.insert(0, str(REFERENCE))
import record as r

BASE = REFERENCE / "runs"
KEY = "+".join(map(str, range(14)))
ARCHIVE = BASE / f"plate-{KEY}.json"
SCHEDULE = (256, 160, 256, 160, 256, 160)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def measure(exe, limit):
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "out"
        _, timing = r.measure(
            [
                str(exe),
                "plate",
                str(r.DATA),
                str(r.FIX),
                str(r.PROFILE),
                "8",
                "3",
                str(r.SEEDS["plate"]),
                str(r.GROUPS),
                str(out),
                "--exclude-omnium",
                "--also",
                str(r.PROFILES[1]),
                "--also",
                str(r.PROFILES[2]),
                "--memory-mib",
                str(limit),
                *r.JOBS,
            ]
        )
        complete = json.loads((out / "complete.json").read_text())
        resources = json.loads((out / "resources.json").read_text())
        rows = []
        for i, summary in enumerate(complete["jobs"]):
            row = {
                p.stem: json.loads(p.read_bytes())
                for p in (out / str(i)).glob("*.json")
            }
            row["summary"] = summary
            rows.append(row)
        content = (r.encode(rows) + "\n").encode()
        require(content == ARCHIVE.read_bytes(), "job output")
        return dict(
            limit=limit,
            digest=sha256(content).hexdigest(),
            timing=timing,
            complete=complete,
            resources=resources,
        )


def grants(resource, costs):
    remaining = list(costs)
    available = resource["limit_bytes"] - resource["shared_bytes"]
    result = []
    # Eight logical processors, up to three jobs per wave in this benchmark.
    while remaining:
        count = min(3, len(remaining))
        while count and sum(remaining[:count]) > available:
            count -= 1
        require(count > 0, "job does not fit")
        result.extend(8 // count + int(j < 8 % count) for j in range(count))
        del remaining[:count]
    return result


def check(path):
    with (BASE / "time.csv").open() as f:
        baseline = next(csv.DictReader(f))
    digest = sha256(ARCHIVE.read_bytes()).hexdigest()
    require(
        baseline["jobs"] == KEY and baseline["digest"] == digest, "benchmark reference"
    )
    reference = json.loads((BASE / "resources.jsonl").read_text().splitlines()[0])
    records = [json.loads(line) for line in path.read_text().splitlines()]
    require(tuple(x["limit"] for x in records) == SCHEDULE, "schedule")
    for run, x in enumerate(records):
        require(
            x["complete"] == reference["complete"] and x["digest"] == digest,
            "decisions",
        )
        resource = x["resources"]
        for k, v in reference["resources"].items():
            if k not in ("workers", "limit_bytes"):
                require(resource[k] == v, k)
        require(resource["limit_bytes"] == x["limit"] * 2**20, "memory")
        require(
            len(resource["workers"]) == 42
            and resource["workers"] == grants(resource, resource["request_bytes"]),
            "grants",
        )
        expected = [
            [3 * i + a for i in range(start, min(14, start + 6))]
            for start in range(0, 14, 6)
            for a in range(3)
        ]
        batches = resource["verification_batches"]
        require([b["jobs"] for b in batches] == expected, "jobs")
        for b in batches:
            require(1 <= b["workers"] <= 8, "batch grant")
            require(
                b["reserved_bytes"]
                == max(resource["request_bytes"][j] for j in b["jobs"]),
                "scratch",
            )
            require(
                b["reserved_bytes"] + resource["shared_bytes"]
                <= resource["limit_bytes"],
                "reservation",
            )
            require(
                b["before"] == 6 * len(b["jobs"])
                and 1 <= b["candidates"] < b["before"],
                "sharing",
            )
        require(
            [b["workers"] for b in batches]
            == grants(resource, [b["reserved_bytes"] for b in batches]),
            "verification grants",
        )
        sizes = [b["candidates"] for b in batches]
        require(sizes == [10, 14, 14, 19, 14, 16, 8, 9, 10], "batch membership")
        if run == 0:
            print("jobs 42 unchanged", digest)
            print("before 252 after", sum(sizes), "batches", *sizes)
        t = x["timing"]
        require(
            all(isfinite(float(v)) and float(v) >= 0 for v in t.values()), "measurement"
        )
        require(
            float(t["wall_s"]) > 0
            and float(t["user_s"]) > 0
            and int(t["max_rss_kib"]) > 0,
            "timing",
        )
    wall = float(baseline["wall_s"])
    cpu = float(baseline["user_s"]) + float(baseline["sys_s"])
    print(
        f"before n=1 wall={wall:.3f} CPU={cpu:.3f} peak_MiB={int(baseline['rss_kib'])/1024:.3f}"
    )
    for limit in dict.fromkeys(SCHEDULE):
        subset = [x["timing"] for x in records if x["limit"] == limit]
        times = [float(t["wall_s"]) for t in subset]
        costs = [float(t["user_s"]) + float(t["sys_s"]) for t in subset]
        peak = max(t["max_rss_kib"] for t in subset) / 1024
        print(
            f"limit_MiB={limit} n={len(times)} wall={median(times):.3f} [{min(times):.3f},{max(times):.3f}] CPU={median(costs):.3f} peak_MiB={peak:.3f} speedup={wall/median(times):.3f} CPU_ratio={cpu/median(costs):.3f}"
        )


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if len(sys.argv) == 3:
        exe = Path(sys.argv[2]).resolve()
        with path.open("x") as f:
            for limit in SCHEDULE:
                result = measure(exe, limit)
                print(r.encode(result), file=f, flush=True)
                print(limit, result["timing"], file=sys.stderr, flush=True)
    check(path)
