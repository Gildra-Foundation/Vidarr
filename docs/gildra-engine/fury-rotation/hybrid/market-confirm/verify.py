"""Verify the workload, all receipts and both worker budgets independently."""

import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import runpy
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "equipped-market/runs"
tools = runpy.run_path(str(HERE.parent / "party-reuse/compare.py"))
require = tools["require"]
grants = tools["grants"]
KEY = "+".join(map(str, range(14)))


def budget(info, rows):
    shares = [0] * len(rows)
    for stage, counts in [
        ("verification", [11, 17, 17, 20, 18, 18, 11, 10, 10]),
        ("refinement", [12, 11, 15]),
    ]:
        indices = [
            i
            for i, row in enumerate(rows)
            if stage == "verification" or "refined" in row
        ]
        expected = []
        for actor in range(3):
            local = [i for i in indices if i % 3 == actor]
            expected.extend(local[j : j + 6] for j in range(0, len(local), 6))
        expected.sort(key=lambda xs: xs[0])
        batches = info[stage + "_batches"]
        scratch = [max(info["request_bytes"][j] for j in jobs) for jobs in expected]
        workers = grants(info, scratch)
        for jobs, b, slots, limit, n in zip(
            expected, batches, workers, scratch, counts, strict=True
        ):
            require(
                b
                == dict(
                    jobs=jobs,
                    before=6 * len(jobs),
                    candidates=n,
                    reserved_bytes=limit,
                    workers=slots,
                ),
                stage,
            )
            if stage == "refinement":
                for j in jobs:
                    shares[j] = slots
    require(info["refinement_workers"] == shares, "scatter")


def verify(root):
    data = (BASE / f"plate-{KEY}.json").read_bytes()
    rows = json.loads(data)
    original = json.loads((BASE / "resources.jsonl").read_text().splitlines()[0])
    before = original["resources"]
    require(
        len(rows) == 42 and sum("refined" in r for r in rows) == 13, "original count"
    )
    require(
        original["complete"]["jobs"] == [r["summary"] for r in rows],
        "original decisions",
    )
    digest = sha256(data).hexdigest()
    print("jobs", len(rows), "digest", digest)
    stats = []
    for label, count in [("serial", 1), ("joined", 3), ("small", 1)]:
        path = root / label
        with (path / "time.csv").open() as f:
            clocks = list(csv.DictReader(f))
        raw = [
            json.loads(line)
            for line in (path / "resources.jsonl").read_text().splitlines()
        ]
        values = []
        for run, t, row in zip(range(count), clocks, raw, strict=True):
            require(
                (t["mode"], t["jobs"], int(t["resident"]), t["digest"])
                == ("plate", KEY, 3, digest),
                "run",
            )
            require(int(t["run"]) == row["run"] == run, "id")
            require(row["complete"] == original["complete"], "decisions")
            info = row["resources"]
            if label != "serial":
                same = dict(before)
                if label == "small":
                    same["limit_bytes"] = 160 * 2**20
                    same["workers"] = grants(same, same["request_bytes"])
                    blocks = before["verification_batches"]
                    slots = grants(same, [b["reserved_bytes"] for b in blocks])
                    same["verification_batches"] = [
                        dict(b, workers=w) for b, w in zip(blocks, slots, strict=True)
                    ]
                require(
                    {k: v for k, v in info.items() if not k.startswith("refinement_")}
                    == {
                        k: v for k, v in same.items() if not k.startswith("refinement_")
                    },
                    "other work",
                )
                budget(info, rows)
            else:
                require(info == before, "reference")
            values.append(
                [
                    float(t["wall_s"]),
                    float(t["user_s"]) + float(t["sys_s"]),
                    int(t["rss_kib"]) / 1024,
                ]
            )
            require(all(isfinite(v) and v > 0 for v in values[-1]), "timing")
        wall, cpu, rss = zip(*values)
        print(
            label,
            "runs",
            count,
            f"wall {median(wall):.6f} [{min(wall):.6f},{max(wall):.6f}] cpu {median(cpu):.6f} peak_MiB {max(rss):.3f}",
        )
        stats.append([median(wall), median(cpu)])
    print("checks 252 -> 132 refinements 78 -> 38")
    print(
        f"wall ratio {stats[0][0]/stats[1][0]:.3f} CPU ratio {stats[0][1]/stats[1][1]:.3f}"
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
