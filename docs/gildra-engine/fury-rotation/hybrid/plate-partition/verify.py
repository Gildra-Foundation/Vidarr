"""Cross-check every contiguous split of each frozen market batch."""

import csv
from itertools import chain
import json
from pathlib import Path
import subprocess
import sys
from extract import RUNS, require


def distinct(rows):
    return len(set(chain.from_iterable(rows)))


def accounting(rows, ranges):
    sizes = [1 + distinct(rows[a:b]) for a, b in ranges]
    return (sum(sizes), len(ranges), tuple(-b for a, b in ranges)), sizes


def exhaustive(rows):
    out = []
    n = len(rows)
    for mask in range(1 << max(0, n - 1)):
        lo = 0
        ranges = []
        for hi in range(1, n + 1):
            if hi == n or mask >> (hi - 1) & 1:
                ranges.append((lo, hi))
                lo = hi
        score, sizes = accounting(rows, ranges)
        if max(sizes, default=0) <= 33:
            out.append((score, ranges))
    return min(out)[1]


def greedy(rows):
    a = 0
    while a < len(rows):
        b = a + 1
        while b < len(rows) and distinct(rows[a : b + 1]) <= 32:
            b += 1
        yield a, b
        a = b


def solve(rows):
    text = "".join(" ".join(map(str, chain.from_iterable(row))) + "\n" for row in rows)
    run = subprocess.run(
        [sys.argv[1]], input=text, text=True, capture_output=True, check=True
    )
    chosen = [tuple(map(int, line.split())) for line in run.stdout.splitlines()]
    require(chosen == exhaustive(rows), "nonoptimal")
    return chosen, list(map(int, run.stderr.split()))


with Path(__file__).with_name("keys.tsv").open() as f:
    data = list(csv.DictReader(f, delimiter="\t"))
require(len(data) == 504, "incomplete")
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow("case stage actor method jobs sizes candidates groups".split())
time = csv.writer(sys.stderr, lineterminator="\n")
time.writerow("case stage actor calls ns1 ns2 ns3".split())
for case in ("pinned", "equipped"):
    resources = json.loads((RUNS / case / "resources.jsonl").read_bytes())["resources"]
    for stage, groups in (("verification", 4096), ("refinement", 16384)):
        for actor in range(3):
            ids = []
            rows = []
            base = None
            for i in range(actor, 42, 3):
                items = [r for r in data if r["case"] == case and int(r["job"]) == i]
                require(len(items) == 6 and items[0]["index"] == "0", (case, i))
                if stage == "refinement" and items[0]["refine"] == "0":
                    continue
                vectors = [
                    tuple(
                        int(r[k])
                        for k in (
                            "strength",
                            "armor",
                            "bonus",
                            "crit",
                            "haste",
                            "mastery",
                            "vers",
                        )
                    )
                    for r in items
                ]
                if base is None:
                    base = vectors[0]
                require(base == vectors[0] and len(set(vectors)) == 6, i)
                rows.append(vectors[1:])
                ids.append(i)
            old = [(a, min(a + 6, len(rows))) for a in range(0, len(rows), 6)]
            groups0 = [
                b for b in resources[stage + "_batches"] if b["jobs"][0] % 3 == actor
            ]
            require([ids[a:b] for a, b in old] == [b["jobs"] for b in groups0], ids)
            require(accounting(rows, old)[1] == [b["candidates"] for b in groups0], ids)
            actual, times = solve(rows)
            require(len(times) == 3 and min(times) > 0, times)
            label = [case, stage, ["Elkardia", "MID1", "MID2"][actor]]
            time.writerow([*label, 1000, *times])
            for method, ranges in (
                ("fixed", old),
                ("greedy", list(greedy(rows))),
                ("optimal", actual),
            ):
                (cost, _, _), sizes = accounting(rows, ranges)
                writer.writerow(
                    [
                        *label,
                        method,
                        "+".join(str(b - a) for a, b in ranges),
                        "+".join(map(str, sizes)),
                        cost,
                        groups,
                    ]
                )
