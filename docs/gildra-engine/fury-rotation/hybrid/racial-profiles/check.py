"""Validate 12 paired forecasts per seed and compare exact bytes on every rerun."""

from pathlib import Path
import csv
from itertools import product
from math import isclose, isfinite
from statistics import median
import sys

here = Path(__file__).resolve().parent
cases = {"scores": (32, 681289), "confirm": (1024, 1681289)}


def need(ok, what):
    if not ok:
        raise ValueError(what)


def validate(key, edge=False):
    groups, seed = cases[key]
    pending = set(
        product(["Elkardia", "Mid1", "Mid2"], ["Thane", "Slayer"], ["orc", "troll"])
    )
    table = {}
    path = here / (key + ".tsv")
    if edge:
        path = here.parent / "racial-idle" / ("edge-" + key + ".tsv")
    with path.open() as source:
        for row in csv.DictReader(source, delimiter="\t"):
            ident = row["control"], row["branch"], row["race"]
            pending.remove(ident)
            v = {k: float(n) for k, n in list(row.items())[3:]}
            need(all(map(isfinite, v.values())), row)
            need((v["groups"], v["seed"]) == (groups, seed), row)
            duration = 15 if ident[2] == "orc" else (12 if v["reck_casts"] else 0)
            need(
                isclose(v["seconds"], duration) and v["casts"] == int(bool(duration)),
                row,
            )
            need(
                isclose(
                    v["delta_pct"], 100 * (v["dps"] / v["base_dps"] - 1), abs_tol=1e-10
                ),
                row,
            )
            need(
                v["base_rows"] > 0
                and v["rows"] > 0
                and min(v["se_pp"], v["se"], v["base_se"]) >= 0,
                row,
            )
            need(v["duration_us"] == (119749000 if edge else 120000000), row)
            if ident[2] == "orc" and edge:
                need(
                    v["base_rows"] == v["rows"]
                    and v["base_rampage"] == v["rampage"]
                    and v["delta_pct"] > 0,
                    row,
                )
            table[ident] = v
    need(not pending, pending)
    return table


def record(binary):
    from measure_hybrid_scaling import measure, PARAMS

    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("series", "workers", *PARAMS))
    for key, workers in [("scores", w) for w in [1, 4, 4, 1, 1, 4]] + [("confirm", 4)]:
        got, cost = measure([binary, str(workers), *map(str, cases[key])])
        need(got == (here / (key + ".tsv")).read_bytes(), (key, workers))
        out.writerow((key, workers, *(cost[k] for k in PARAMS)))
        sys.stdout.flush()


def report():
    small = validate("scores")
    large = validate("confirm")
    for key in cases:
        edge = validate(key, True)
        need(len(edge) == 12, key)
    for race in ["orc", "troll"]:
        gains = [v["delta_pct"] for k, v in large.items() if k[2] == race]
        error = [v["se_pp"] for k, v in large.items() if k[2] == race]
        spread = [
            abs(v["delta_pct"] - small[k]["delta_pct"])
            for k, v in large.items()
            if k[2] == race
        ]
        print(
            race,
            "min_max_gain_pct",
            min(gains),
            max(gains),
            "max_se_pp",
            max(error),
            "max_repeat_diff_pp",
            max(spread),
        )
    with (here / "time.csv").open() as source:
        rows = list(csv.DictReader(source))
    need(len(rows) == 7, rows)
    for name, w, n in [("scores", "1", 3), ("scores", "4", 3), ("confirm", "4", 1)]:
        data = [r for r in rows if r["workers"] == w and r["series"] == name]
        need(len(data) == n, data)
        wall = [float(r["wall_s"]) for r in data]
        cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in data]
        rss = max(int(r["max_rss_kib"]) for r in data) / 1024
        print(
            name,
            w,
            "wall_s",
            min(wall),
            median(wall),
            max(wall),
            "cpu_s",
            median(cpu),
            "rss_mib",
            rss,
        )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        record(sys.argv[1])
    else:
        report()
