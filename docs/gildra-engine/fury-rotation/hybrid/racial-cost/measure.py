"""One fresh process per mode, duration and repeat. No external simulation."""

from pathlib import Path
from statistics import median, mean
from itertools import product
from math import isclose, isfinite
import csv
import sys

here = Path(__file__).resolve().parent
modes = ["exact", "sample"]
durations = (1300, 2600, 3900, 6000, 12000, 15000, 16000, 120000)


def need(check, case):
    if not check:
        raise ValueError(case)


def times(binary):
    from measure_hybrid_scaling import PARAMS, measure

    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("repeat", "ms", "mode", *PARAMS))
    for rep in range(3):
        for ms in durations:
            for mode in modes[:: 1 if rep % 2 == 0 else -1]:
                lines = (here / (mode + ".tsv")).read_bytes().splitlines(keepends=True)
                expected = lines[0] + b"".join(
                    row for row in lines[1:] if int(row.split(b"\t")[2]) == ms
                )
                got, cost = measure([binary, mode, str(ms)])
                need(got == expected, (rep, ms, mode))
                out.writerow([rep, ms, mode, *(cost[k] for k in PARAMS)])
                sys.stdout.flush()


def read(mode):
    rows = {}
    with (here / (mode + ".tsv")).open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            key = r["branch"], r["race"], int(r["ms"])
            need(key not in rows, key)
            if r["status"] == "limit":
                need(
                    mode == "exact" and all(x == "-" for x in list(r.values())[4:]), key
                )
                rows[key] = None
            else:
                work, dps, se, casts, seconds = map(float, list(r.values())[4:])
                need(
                    r["status"] == "ok"
                    and isfinite(dps)
                    and dps > 0
                    and isfinite(se)
                    and se >= 0
                    and work > 0,
                    r,
                )
                need(mode == "sample" or (work <= 32768 and se == 0), key)
                need(
                    isclose(casts, 1.0)
                    and isclose(
                        seconds, min(key[2] / 1000, 15 if key[1] == "orc" else 12)
                    ),
                    key,
                )
                rows[key] = dps, se
    need(
        rows.keys() == set(product(["Slayer", "Thane"], ["orc", "troll"], durations)),
        mode,
    )
    return rows


def verify():
    exact, sampled = map(read, modes)
    diff = []
    for k, data in exact.items():
        if data is None:
            continue
        dps = data[0]
        est, se = sampled[k]
        diff.append(abs(est / dps - 1) * 100)
        need(abs(est - dps) <= 5 * se + 1e-7, (k, est, dps, se))
    print(
        "solved",
        len(diff),
        "limited",
        len(exact) - len(diff),
        "mean_abs_pct",
        mean(diff),
        "max_abs_pct",
        max(diff),
    )
    groups = {}
    with (here / "time.csv").open() as f:
        for r in csv.DictReader(f):
            k = int(r["ms"]), r["mode"], int(r["repeat"])
            need(k not in groups, k)
            groups[k] = (
                float(r["wall_s"]) * 1e3,
                (float(r["user_s"]) + float(r["sys_s"])) * 1e3,
                int(r["max_rss_kib"]) / 1024,
            )
            need(all(isfinite(v) and v > 0 for v in groups[k]), k)
    need(groups.keys() == set(product(durations, modes, range(3))), "missing time")
    print("ms mode solved wall_min_ms wall_med_ms wall_max_ms cpu_med_ms peak_MiB")
    for ms, mode in product(durations, modes):
        wall, cpu, rss = zip(*(groups[ms, mode, r] for r in range(3)))
        table = sampled if mode == "sample" else exact
        solved = sum(v is not None and k[2] == ms for k, v in table.items())
        print(
            ms,
            mode,
            solved,
            *(
                round(v, 3)
                for v in (min(wall), median(wall), max(wall), median(cpu), max(rss))
            )
        )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        times(sys.argv[1])
    else:
        verify()
