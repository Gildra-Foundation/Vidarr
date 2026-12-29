"""Recompute the resource summary and verify that all local IDs made it through."""

import csv
from pathlib import Path
from statistics import median
import sys

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent


def read(name, sep="\t"):
    with (root / name).open() as f:
        return list(csv.DictReader(f, delimiter=sep))


def require(ok, label):
    if not ok:
        raise ValueError(label)


pilot = read("pilot.tsv")
rows = read("scores.tsv")
times = read("time.csv", ",")
require(len(pilot) == 18 and len(rows) == 108 and len(times) == 6, "record counts")
actor_names = ["Elkardia", "Mid1", "Mid2"]
offers = [
    [0, 1, 2, 3, 4, 5],
    [0, 2, 4, 5, 6, 7],
    [0, 4, 3, 5, 2, 8],
    [0, 7, 5, 1, 2, 3],
    [0, 0, 1, 2, 3, 4],
    [0, 4, 5, 1, 2, 3],
]
leaders = [ids.index(max(ids)) for ids in offers]
seeds = set()
for j, actor in enumerate(actor_names):
    vectors = {}
    unresolved = 0
    for i, leader in enumerate(leaders):
        offset = j * 6 + i
        start = pilot[offset]
        require(
            (
                start["actor"],
                int(start["market"]),
                int(start["seed"]),
                int(start["groups"]),
            )
            == (actor, i, 859801, 32),
            "pilot",
        )
        require(
            start["stage"] == "pilot" and start["ranking"].count("GearRow {") == 6,
            "frozen rows",
        )
        require(
            start["ranking"].count(f"against_pick: Some(({leader}, Gain") == 6,
            "frozen pick",
        )
        seen = set()
        flags = set()
        for rank, row in enumerate(rows[6 * offset : 6 * offset + 6], 1):
            require(
                (row["actor"], int(row["market"]), int(row["rank"]), int(row["pick"]))
                == (actor, i, rank, leader),
                "reference",
            )
            seen.add(int(row["index"]))
            seeds.add(int(row["seed"]))
            flags.add(row["unresolved"])
            vector = int(row["vector"])
            require(vector == offers[i][int(row["index"])], "stat vector")
            stats = tuple(row[k] for k in ("dps", "se", "gain_pct"))
            require(vectors.setdefault(vector, stats) == stats, "duplicate score")
            if vector == 0:
                require(
                    (float(row["unpaired_pp"]) > 0) == (int(row["index"]) != 0),
                    "baseline contrast",
                )
        require(seen == set(range(6)), "one result per input")
        require(flags in ({"true"}, {"false"}), "resolution")
        unresolved += "true" in flags
    require(set(vectors) == set(range(9)), "distinct inputs")
    print(actor, "unresolved", unresolved, "of", len(offers))
following = (859801 + 32 * (0x9E3779B97F4A7C15 << 32)) % (1 << 64)
require(seeds == {following}, "disjoint seed")
print("markets 18 inputs 108 distinct 27 seed", next(iter(seeds)))
speed = {}
for method in ("separate", "shared"):
    subset = [t for t in times if t["method"] == method]
    require(
        [(int(t["run"]), int(t["workers"])) for t in subset]
        == [(1, 2), (2, 2), (3, 2)],
        "runs",
    )
    wall = [float(t["wall_s"]) for t in subset]
    cpu = [float(t["user_s"]) + float(t["sys_s"]) for t in subset]
    peak = max(int(t["max_rss_kib"]) for t in subset)
    require(min(wall) > 0 and min(cpu) > 0 and peak > 0, "timing")
    print(
        f"{method} wall_s={median(wall):.6f} [{min(wall):.6f},{max(wall):.6f}] cpu_s={median(cpu):.6f} peak_kib={peak}"
    )
    speed[method] = median(wall)
print(f"speedup {speed['separate']/speed['shared']:.3f}")
