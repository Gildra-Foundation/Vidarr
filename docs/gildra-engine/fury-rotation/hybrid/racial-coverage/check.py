"""Verify the frozen matrix, reference snapshots and mutation evidence."""

import csv
from pathlib import Path
from statistics import median


def rows(name):
    with Path(__file__).with_name(name).open() as source:
        return list(
            csv.DictReader(source, delimiter="\t" if name.endswith("tsv") else ",")
        )


data = rows("scores.tsv")
before = rows("before.tsv")
assert len(data) == 108 and len(before) == 12
assert [r for r in data if r["actual"] == "1"] == before
print("Equipped results unchanged from 56937dca:", len(before))
assert len(rows("spells.csv")) == 41 and len(rows("blocked.csv")) == 130
m = rows("mutations.csv")
assert [r["status"] for r in m] == ["clean"] + ["killed"] * 11 + ["clean"]
assert all(r["failed"] and r["tests"] == "7" and r["exit"] == "101" for r in m[1:-1])
print("Mutations killed:", len(m) - 2)
for workers in ("1", "2"):
    runs = [r for r in rows("time.csv") if r["workers"] == workers]
    assert len(runs) == 3
    elapsed = [float(r["wall_s"]) for r in runs]
    cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in runs]
    print(
        workers,
        "workers, wall median [min, max], CPU median (s), peak RSS (MiB)",
        *(
            round(x, 3)
            for x in [
                median(elapsed),
                min(elapsed),
                max(elapsed),
                median(cpu),
                max(int(r["max_rss_kib"]) for r in runs) / 1024,
            ]
        )
    )
