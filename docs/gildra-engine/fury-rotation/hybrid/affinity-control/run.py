"""Audit fixed inputs, forecast identities and repeat costs on Linux."""

import csv
from itertools import product
from pathlib import Path
from statistics import mean, median
import sys

sys.path.insert(0, str(Path.cwd()))
from measure_hybrid_scaling import measure, PARAMS

races = ("pandaren", "nightborne", "dwarf", "haranir_horde", "haranir_alliance")
controls = ("Elkardia", "Mid1", "Mid2")
branches = ("Slayer", "Thane")
keys = set(product(controls, branches, races))
plan = [
    (2600, 1, 0, 0),
    (2600, 1, 1024, 701901),
    (3900, 1, 0, 0),
    (3900, 1, 1024, 701901),
    (120000, 1, 64, 701902),
    (120000, 4, 64, 701902),
    (120000, 4, 1024, 701903),
]


def run(root, binary):
    root.mkdir()
    with (root / "time.csv").open("x") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["ms", "workers", "groups", "seed", "repeat", *PARAMS])
        for rep in range(3):
            for args in plan if rep != 1 else reversed(plan):
                ms, workers, groups, seed = args
                result, cost = measure([binary, *map(str, args)])
                target = root / f"{ms}-{groups}.csv"
                if not target.exists():
                    target.write_bytes(result)
                if target.read_bytes() != result:
                    raise ValueError(f"Different forecast {args} repeat {rep}")
                out.writerow([*args, rep, *[cost[k] for k in PARAMS]])
                f.flush()


def forecast(root, ms, groups, seed):
    data = {}
    with (root / f"{ms}-{groups}.csv").open() as f:
        for r in csv.DictReader(f):
            k = r["control"], r["branch"], r["race"]
            if k in data or (int(r["ms"]), int(r["groups"]), int(r["seed"])) != (
                ms,
                groups,
                seed,
            ):
                raise ValueError(r)
            if r["work"] == "limit":
                if (
                    ms != 3900
                    or groups != 0
                    or k[:2] != ("Mid2", "Slayer")
                    or any(list(r.values())[7:])
                ):
                    raise ValueError(r)
                data[k] = None
            else:
                if int(r["work"]) <= 0 or not float(r["dps"]) > 0:
                    raise ValueError(r)
                data[k] = [
                    float(r[field]) for field in ("dps", "gain_pct", "gain_se_pp")
                ]
    if set(data) != keys:
        raise ValueError(data.keys())
    return data


def check(root):
    for ms in (2600, 3900):
        exact = forecast(root, ms, 0, 0)
        sample = forecast(root, ms, 1024, 701901)
        delta = [abs(100 * (sample[k][0] / v[0] - 1)) for k, v in exact.items() if v]
        gain = [
            abs(sample[k][1] - v[1])
            for k, v in exact.items()
            if v and k[-1] in ("nightborne", "haranir_horde")
        ]
        print(ms, len(delta), "compared", len(exact) - len(delta), "limit")
        print("abs DPS % mean/max", mean(delta), max(delta))
        print("abs passive pp mean/max", mean(gain), max(gain))
    short = forecast(root, 120000, 64, 701902)
    full = forecast(root, 120000, 1024, 701903)
    for k in sorted(keys):
        if k[-1] in ("nightborne", "haranir_horde"):
            print(
                *k, *full[k], "abs delta 64 vs 1024 pp", abs(full[k][1] - short[k][1])
            )
    with (root / "time.csv").open() as f:
        times = list(csv.reader(f))[1:]
    if len(times) != len(plan) * 3:
        raise ValueError(times)
    for args in plan:
        rows = [r for r in times if tuple(map(int, r[:4])) == args]
        if sorted(int(r[4]) for r in rows) != [0, 1, 2]:
            raise ValueError(rows)
        wall = [float(r[5]) for r in rows]
        print(
            *args,
            "seconds (min/median/max)",
            min(wall),
            median(wall),
            max(wall),
            "CPU median",
            median(float(r[6]) + float(r[7]) for r in rows),
            "RSS KiB max",
            max(int(r[8]) for r in rows),
        )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if len(sys.argv) == 3:
        run(root, str(Path(sys.argv[2]).resolve()))
    check(root)
