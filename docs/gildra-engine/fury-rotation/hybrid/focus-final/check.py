"""Reconstruct the paired cut and inspect the same-seed full results."""

import ast
import csv
from hashlib import sha256
from math import isclose, isfinite
from pathlib import Path
from statistics import median
import sys


def need(ok, key):
    if not ok:
        raise ValueError(key)


def read(path):
    raw = path.read_bytes()
    frozen = {}
    retained = {}
    costs = {}
    rows = {}
    for line in raw.decode().splitlines():
        branch, job, stage, rest = line.split(" ", 3)
        need(branch in ("Thane", "Slayer"), branch)
        if job == "work":
            need(branch not in costs, branch)
            costs[branch] = int(stage), int(rest)
            continue
        index = int(job)
        need(index in (0, 1), job)
        actor = branch, index
        if stage in ("frozen", "retain"):
            target = frozen if stage == "frozen" else retained
            need(actor not in target, actor)
            target[actor] = ast.literal_eval(rest)
            continue
        n, id, *values = rest.split()
        n = int(n)
        offset = {8: 0, 16: 8, 32: 8, 192: 40}[n]
        need(
            int(stage) == (55701 + offset * (0x9E3779B97F4A7C15 << 32)) % (1 << 64),
            line,
        )
        key = actor, n
        group = rows.setdefault(key, {})
        need(
            int(id) not in group
            and len(values) == 10
            and all(isfinite(float(v)) for v in values),
            line,
        )
        group[int(id)] = values

    for (actor, n), group in rows.items():
        anchor = frozen[actor][0][0]
        need(n in (8, 16 * (actor[1] + 1), 192), actor)
        need(set(group) == (set(retained[actor]) if n == 192 else set(range(6))), actor)
        leader = next(iter(group))
        dps = lambda i: float(group[i][0])
        above = dps(leader)
        for id, values in group.items():
            score, se, gain, pp, l, delta, err, p, ratio, pse = map(float, values)
            need(above >= score > 0 and min(se, pp, err, pse) >= 0, actor)
            above = score
            need(
                l == leader
                and p == anchor
                and isclose(delta, score - dps(leader), abs_tol=1e-8),
                actor,
            )
            need(isclose(gain, 100 * (score / dps(0) - 1), abs_tol=1e-8), actor)
            need(isclose(ratio, 100 * (score / dps(anchor) - 1), abs_tol=1e-8), actor)
    need(
        len(frozen) == len(retained) == 4 and len(rows) == 12 and len(costs) == 2, path
    )
    return sha256(raw).hexdigest(), frozen, retained, costs, rows


def verify(folder):
    all_hash, frozen, whole, full_work, full_rows = read(folder / "all.txt")
    focus_hash, other, retained, work, rows = read(folder / "focus.txt")
    need(frozen == other and full_rows.keys() == rows.keys(), "orders")
    for actor, order in frozen.items():
        need(
            sorted(i for i, _ in order) == [1, 2, 3, 4, 5]
            and whole[actor] == list(range(6)),
            actor,
        )
        refined = full_rows[actor, 16 * (1 + actor[1])]
        live = {id for id, v in refined.items() if -float(v[5]) <= 3.3 * float(v[6])}
        need(
            len(live) > 1 and retained[actor] == sorted(live | {0, order[0][0]}), actor
        )
    for (actor, n), group in full_rows.items():
        expected = [
            (k, v) for k, v in group.items() if n != 192 or k in retained[actor]
        ]
        need(expected == list(rows[actor, n].items()), actor)
    for branch in ("Thane", "Slayer"):
        need(full_work[branch] == (9, 9 * 192) and work[branch] == (3, 3 * 192), branch)
    print(
        "full and retained rows",
        sum(map(len, full_rows.values())),
        sum(map(len, rows.values())),
    )
    print("final vector-groups", 2 * 9 * 192, 2 * 3 * 192)
    print(
        "all vector-groups", *(2 * (9 * 8 + 6 * 32 + 3 * 16 + v * 192) for v in (9, 3))
    )
    samples = list(csv.DictReader((folder / "time.csv").read_text().splitlines()))
    need(len(samples) == 12, "process count")
    print("workers mode median wall, min, max, CPU seconds, max RSS MiB")
    for workers in ("1", "3"):
        for mode, digest in [("all", all_hash), ("focus", focus_hash)]:
            group = [
                s for s in samples if s["workers"] == workers and s["mode"] == mode
            ]
            need(
                [s["trial"] for s in group] == list("012")
                and all(s["digest"] == digest for s in group),
                mode,
            )
            wall = [float(s["wall_s"]) for s in group]
            cpu = [float(s["user_s"]) + float(s["sys_s"]) for s in group]
            rss = [int(s["rss_kib"]) / 1024 for s in group]
            need(all(isfinite(v) and v > 0 for v in wall + cpu + rss), mode)
            print(
                workers,
                mode,
                *(
                    f"{v:.4f}"
                    for v in (median(wall), min(wall), max(wall), median(cpu), max(rss))
                ),
            )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
