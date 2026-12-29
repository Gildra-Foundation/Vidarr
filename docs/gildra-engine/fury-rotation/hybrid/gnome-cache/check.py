"""Verify the paired predictions, time their repeated preparation, or audit stored timings."""

import csv
from itertools import product
from math import isclose, isfinite
from pathlib import Path
from statistics import median
import sys

here = Path(__file__).resolve().parent


def require(ok, value):
    if not ok:
        raise ValueError(value)


def measure_repeats(binary):
    from measure_hybrid_scaling import measure, PARAMS

    expected = (here / "scores.tsv").read_bytes()
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("workers", *PARAMS))
    for workers in [1, 2, 2, 1, 1, 2]:
        got, usage = measure([binary, str(workers)])
        require(got == expected, workers)
        out.writerow((workers, *(usage[name] for name in PARAMS)))


def check():
    runs = {32: 637401, 128: 1323457, 2048: 2670703}
    expected = set(product(("Elkardia", "Mid1", "Mid2"), ("Slayer", "Thane"), runs))
    for name in ("scores.tsv", "confirm.tsv"):
        with (here / name).open() as source:
            for row in csv.DictReader(source, delimiter="\t"):
                key = row["control"], row["branch"], int(row["groups"])
                expected.remove(key)
                require(int(row["seed"]) == runs[key[-1]], row)
                require((name == "confirm.tsv") == (key[-1] == 2048), row)
                limits = int(row["goblin_cap"]), int(row["gnome_cap"])
                require(
                    limits == ((100, 105) if key[0] == "Elkardia" else (130, 136)), row
                )
                delta = float(row["delta_pct"])
                se = float(row["se_pp"])
                ratio = float(row["gnome_dps"]) / float(row["goblin_dps"])
                require(isclose(delta, 100 * (ratio - 1), abs_tol=1e-10), row)
                require(isfinite(se) and se > 0, row)
                if key[-1] == 2048:
                    print(*key, f"{delta:+.4f}% SE {se:.4f} pp")
    require(not expected, expected)
    with (here / "time.csv").open() as source:
        rows = list(csv.DictReader(source))
        require([int(r["workers"]) for r in rows] == [1, 2, 2, 1, 1, 2], rows)
    for count in (1, 2):
        sample = [r for r in rows if int(r["workers"]) == count]
        wall = [float(r["wall_s"]) for r in sample]
        cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in sample]
        rss = [int(r["max_rss_kib"]) for r in sample]
        require(all(isfinite(v) and v > 0 for v in wall + cpu + rss), sample)
        print(
            count,
            f"wall {median(wall):.3f} [{min(wall):.3f}, {max(wall):.3f}] s, CPU {median(cpu):.3f} s, peak RSS {max(rss)/1024:.2f} MiB",
        )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        check()
    else:
        measure_repeats(Path(sys.argv[1]).resolve())
