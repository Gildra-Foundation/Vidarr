"""Verify the selection using the two complete rounds and the exhaustive final."""

import csv
from math import isfinite
from pathlib import Path
from statistics import median
import sys
from check import need, read


def near(rows):
    return {i for i, data in rows.items() if -float(data[5]) <= 3.3 * float(data[6])}


def verify(folder):
    controls = read(folder / "all.txt")
    _, orders, full, _, all_rows = controls
    times = list(csv.DictReader((folder / "time.csv").read_text().splitlines()))
    need(len(times) == 18, "expected 18 processes")
    for mode in ("all", "prior", "both"):
        digest, frozen, retained, work, rows = read(folder / f"{mode}.txt")
        need(frozen == orders and rows.keys() == all_rows.keys(), mode)
        for key, order in orders.items():
            first = near(all_rows[key, 8])
            second = near(all_rows[key, 16 * (1 + key[1])])
            need(len(second) > 1 and full[key] == list(range(6)), key)
            expect = second | {0, order[0][0]}
            if mode == "both":
                expect |= first
            if mode != "all":
                need(sorted(expect) == retained[key], key)
        for (k, n), group in all_rows.items():
            expected = [
                (i, v) for i, v in group.items() if n != 192 or i in retained[k]
            ]
            need(expected == list(rows[k, n].items()), (mode, k, n))
        final = 0
        for branch in ("Thane", "Slayer"):
            # Two expensive candidates are common to both lists, in addition
            # to equipped. The other six candidates are each list-specific.
            a, b = [set(retained[branch, j]) for j in (0, 1)]
            need({0, 3, 5} <= a and {0, 1, 4} <= b, branch)
            count = len(a) + len(b) - 3
            need(work[branch] == (count, count * 192), branch)
            final += count * 192
        print(
            mode,
            "rows, final vector-groups, total",
            sum(map(len, rows.values())),
            final,
            final + 624,
        )
        for workers in ("1", "3"):
            sample = [s for s in times if s["workers"] == workers and s["mode"] == mode]
            need(
                [s["trial"] for s in sample] == list("012")
                and all(s["digest"] == digest for s in sample),
                mode,
            )
            wall = [float(s["wall_s"]) for s in sample]
            cpu = [float(s["user_s"]) + float(s["sys_s"]) for s in sample]
            rss = [int(s["rss_kib"]) / 1024 for s in sample]
            need(all(isfinite(v) and v > 0 for v in wall + cpu + rss), mode)
            print(
                workers,
                "wall median min max CPU RSS MiB",
                *(
                    f"{v:.4f}"
                    for v in (median(wall), min(wall), max(wall), median(cpu), max(rss))
                ),
            )
    for n in (8, 32, 192):
        group = all_rows[("Thane", 1), n]
        item = group[2]
        print(
            "Thane list 1 ID 2 groups, leader, deficit, paired SE",
            n,
            next(iter(group)),
            -float(item[5]),
            item[6],
        )
    need(
        2 in near(all_rows[("Thane", 1), 8]) - near(all_rows[("Thane", 1), 32]),
        "missing pilot-only regression",
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
