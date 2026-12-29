"""Recompute the physical sample range, overlapping inputs and reported errors."""

from ast import literal_eval
import csv
from hashlib import sha256
from itertools import product
from math import isclose, isfinite
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent


def read(name):
    with (HERE / name).open() as stream:
        return list(csv.DictReader(stream))


def require(ok, where):
    if not ok:
        raise ValueError(where)


def check():
    source = (HERE / "rows.txt").read_bytes()
    seed = (55701 + (0x9E3779B97F4A7C15 << 32) * 40) % 2**64
    frozen = {}
    rankings = {}
    for line in source.decode().splitlines():
        branch, lid, tag, tail = line.split(maxsplit=3)
        key = branch, int(lid)
        if tag == "frozen":
            require(key not in frozen, key)
            pairs = literal_eval(tail)
            require(sorted(i for i, _ in pairs) == list(range(1, 6)), key)
            require(all(x[1] >= y[1] for x, y in zip(pairs, pairs[1:])), key)
            frozen[key] = dict(pairs)
        else:
            require(key in frozen and int(tag) == seed, key)
            n, local, dps, se, gain, pp, leader, delta, error = map(float, tail.split())
            require(
                n == 128
                and all(isfinite(x) for x in (dps, se, gain, pp, delta, error)),
                key,
            )
            require(dps > 0 and se > 0 and min(pp, error) >= 0, key)
            rankings.setdefault(key, []).append(
                (local, dps, se, gain, pp, leader, delta, error)
            )
    require(
        set(rankings) == set(frozen) == set(product(("Thane", "Slayer"), range(3))),
        "matrix",
    )
    shared = {}
    for key, rows in rankings.items():
        branch, i = key
        require(sorted(r[0] for r in rows) == list(range(6)), key)
        require(all(a[1] >= b[1] for a, b in zip(rows, rows[1:])), key)
        first = rows[0]
        base = next(r for r in rows if r[0] == 0)
        for local, dps, se, gain, pp, leader, delta, error in rows:
            require(
                leader == first[0] and isclose(delta, dps - first[1], abs_tol=1e-8), key
            )
            require(abs(se - first[2]) - 1e-8 <= error <= se + first[2] + 1e-8, key)
            require(isclose(gain, 100 * (dps / base[1] - 1), abs_tol=1e-8), key)
            identity = branch, i + int(local) if local else 0
            values = frozen[key].get(local), dps, se, gain, pp
            require(shared.setdefault(identity, values) == values, identity)
    require(len(shared) == 16, "reuse")
    print("final seed", seed)
    print(
        "lists",
        len(rankings),
        "rows",
        sum(map(len, rankings.values())),
        "unique",
        len(shared),
    )
    print("final vector groups", len(shared) * 128, "separate", 6 * 6 * 128)
    print(
        "all vector groups",
        len(shared) * 128 + 2 * (8 * 8 + 6 * 32 + 2 * 16),
        "separate",
        6 * 6 * 128 + 2 * (8 * 8 + 6 * 32 + 2 * 16),
    )
    edits = read("mutations.csv")
    require(
        len(edits) == len({r["mutation"] for r in edits}) == 21, "mutation identities"
    )
    require(
        edits[0]["mutation"] == "baseline" and edits[-1]["mutation"] == "restored",
        "controls",
    )
    for j, row in enumerate(edits):
        changed = 0 < j < len(edits) - 1
        require(row["tests"] == "3" and row["exit"] == ("101" if changed else "0"), row)
        require(
            row["status"] == ("killed" if changed else "clean")
            and bool(row["failed"]) == changed,
            row,
        )
    print("mutants caught", len(edits) - 2)
    timing = read("time.csv")
    require(
        len(timing) == 12
        and all(t["digest"] == sha256(source).hexdigest() for t in timing),
        "repeat",
    )
    print("mode workers wall_median_s min_s max_s cpu_median_s peak_MiB")
    for workers in ("1", "2"):
        for mode in ("separate", "joint"):
            rows = [t for t in timing if t["mode"] == mode and t["workers"] == workers]
            require(sorted(t["trial"] for t in rows) == ["0", "1", "2"], mode)
            wall = [float(t["wall_s"]) for t in rows]
            cpu = median(float(t["user_s"]) + float(t["sys_s"]) for t in rows)
            rss = max(int(t["rss_kib"]) for t in rows) / 1024
            print(
                mode,
                workers,
                *(f"{v:.3f}" for v in [median(wall), min(wall), max(wall), cpu, rss]),
            )


if __name__ == "__main__":
    check()
