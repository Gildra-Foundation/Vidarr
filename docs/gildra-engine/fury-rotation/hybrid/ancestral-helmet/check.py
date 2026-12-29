"""One fixed choice, one predeclared schedule, repeated by worker count."""

import csv
from math import isclose, isfinite, sqrt
from statistics import mean, stdev
from pathlib import Path
import os
import subprocess
import sys
import time

here = Path(__file__).resolve().parent


def require(cond, case):
    if not cond:
        raise ValueError(case)


def record(binary, dest, realm):
    dest.mkdir()
    with (dest / "times.csv").open("x") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["workers", "wall_s", "cpu_s", "peak_kib", "load_start"])
        for n in (1, 4):
            path = dest / f"pair-{n}.csv"
            with path.open("xb") as file:
                load = os.getloadavg()[0]
                start = time.perf_counter()
                with subprocess.Popen(
                    [binary, str(n), str(realm)], stdout=file
                ) as proc:
                    _, status, u = os.wait4(proc.pid, 0)
                    proc.returncode = os.waitstatus_to_exitcode(status)
                    require(proc.returncode == 0, (n, status))
                elapsed = time.perf_counter() - start
            out.writerow([n, elapsed, u.ru_utime + u.ru_stime, u.ru_maxrss, load])
            f.flush()


def analyze(root, seed0):
    a, b = [root / f"pair-{i}.csv" for i in [1, 4]]
    require(a.read_bytes() == b.read_bytes(), "worker dependence")
    with a.open() as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 16, len(rows))
    changes, ratios, errors = [], [], []
    for i, r in enumerate(rows):
        require((int(r["seed"]), int(r["groups"])) == (seed0 + i * 1000003, 2048), r)
        reference, alternative, g, se = [
            float(r[k]) for k in ("reference", "alternative", "gain_pct", "se_pp")
        ]
        require(
            all(isfinite(x) for x in (reference, alternative, g, se))
            and min(reference, alternative, se) > 0,
            r,
        )
        require(isclose(g, 100 * (alternative / reference - 1), abs_tol=1e-10), r)
        changes.append(alternative - reference)
        ratios.append(g)
        errors.append(se)
    for name, v in (("dps", changes), ("gain_pct", ratios)):
        m = mean(v)
        se = stdev(v) / sqrt(len(v))
        print(
            name,
            "positive",
            sum(x > 0 for x in v),
            "mean",
            m,
            "between_seed_SE",
            se,
            "mean_over_SE",
            m / se,
            "min",
            min(v),
            "max",
            max(v),
        )
    print(
        "gain_pct combined_internal_SE", sqrt(sum(e * e for e in errors)) / len(errors)
    )
    with (root / "times.csv").open() as f:
        times = list(csv.DictReader(f))
    require([r["workers"] for r in times] == ["1", "4"], times)
    for r in times:
        require(
            all(isfinite(float(x)) and float(x) > 0 for x in list(r.values())[:4]), r
        )


if __name__ == "__main__":
    root = here / "runs" if len(sys.argv) == 1 else Path(sys.argv[2])
    if len(sys.argv) > 1:
        root.mkdir()
    for realm, seed in [(1151, 79168133), (3693, 179168133)]:
        path = root / str(realm)
        if len(sys.argv) > 1:
            record(str(Path(sys.argv[1]).resolve()), path, realm)
        print("realm", realm)
        analyze(path, seed)
