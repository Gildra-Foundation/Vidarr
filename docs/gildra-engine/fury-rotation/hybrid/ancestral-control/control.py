"""Compare exact, sampled and paired Fury projections on fixed inputs."""

import csv
from itertools import product
from math import isclose, isfinite
from pathlib import Path
from statistics import median, mean
import sys

here = Path(__file__).resolve().parent
durations = (1300, 2600, 3900, 6000, 8000, 15000, 120000)
races = {"dark_iron_dwarf": 8, "maghar_orc": 15}
branches = ("Slayer", "Thane")
controls = ("Elkardia", "Mid1", "Mid2")


def check(valid, where):
    if not valid:
        raise ValueError(where)


def plan():
    for rep in range(3):
        for ms in durations:
            for mode in (["exact", "sample"] if rep % 2 == 0 else ["sample", "exact"]):
                yield (
                    mode,
                    ms,
                    1,
                    0 if mode == "exact" else 1024,
                    0 if mode == "exact" else 1692479,
                    rep,
                )
        for workers in ([1, 4] if rep % 2 == 0 else [4, 1]):
            yield ("paired", 120000, workers, 32, 692479, rep)
    yield ("paired", 120000, 4, 1024, 1692481, 0)


def collect(binary, dest):
    sys.path.insert(0, str(Path.cwd()))
    from measure_hybrid_scaling import measure, PARAMS

    dest.mkdir()
    with (dest / "time.csv").open("x") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["mode", "ms", "workers", "groups", "seed", "repeat", *PARAMS])
        for mode, ms, n, groups, seed, rep in plan():
            data, cost = measure(
                [binary, mode, str(n), str(ms), str(groups), str(seed)]
            )
            file = dest / f"{mode}-{ms}-{groups}.csv"
            if rep == 0 and (mode != "paired" or groups == 1024 or n == 1):
                file.write_bytes(data)
            check(data == file.read_bytes(), (mode, ms, n, rep))
            out.writerow([mode, ms, n, groups, seed, rep, *(cost[k] for k in PARAMS)])
            f.flush()


def load(root, mode, ms, groups, seed):
    path = root / f"{mode}-{ms}-{groups}.csv"
    pending = set(
        product(controls if mode == "paired" else controls[:1], branches, races)
    )
    data = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            key = r["control"], r["branch"], r["race"]
            pending.remove(key)
            check(
                None not in r
                and tuple(map(int, [r["ms"], r["groups"], r["seed"]]))
                == (ms, groups, seed),
                r,
            )
            rank = sorted(map(float, r["ratings"].split("/")), reverse=True)
            check(len(rank) == 4 and (key[-1] != "maghar_orc" or rank[1] > rank[2]), r)
            if r["status"] == "limit":
                check(mode == "exact" and all(not x for x in list(r.values())[7:-1]), r)
                continue
            check(r["status"] == "ok", r)
            v = {k: float(x) for k, x in list(r.items())[7:-1] if x}
            check(
                all(map(isfinite, v.values()))
                and v["se"] >= 0
                and v["dps"] > 0
                and v["rows"] > 0,
                v,
            )
            check(
                isclose(v["casts"], 1.0)
                and isclose(v["seconds"], min(ms / 1000, races[key[-1]])),
                v,
            )
            if mode == "exact":
                check(v["se"] == 0 and v["rows"] <= 32768, v)
            if mode == "paired":
                check(
                    min(v["base_se"], v["gain_se_pp"]) >= 0
                    and isclose(
                        v["gain_pct"],
                        100 * (v["dps"] / v["base_dps"] - 1),
                        abs_tol=1e-10,
                    ),
                    v,
                )
            data[key] = v
    check(not pending, pending)
    return data


def verify(root):
    times = {}
    with (root / "time.csv").open() as f:
        for r in csv.DictReader(f):
            k = (r["mode"], *(int(x) for x in list(r.values())[1:6]))
            check(k not in times, k)
            times[k] = (
                1000 * float(r["wall_s"]),
                1000 * (float(r["user_s"]) + float(r["sys_s"])),
                int(r["max_rss_kib"]) / 1024,
            )
            check(all(isfinite(x) and x > 0 for x in times[k]), k)
    check(list(times) == list(plan()), "schedule")
    print(
        "mode ms workers groups solved wall_min_ms wall_med_ms wall_max_ms cpu_med_ms peak_MiB"
    )
    series = {}
    for mode, ms, n, g, s, rep in plan():
        if rep != 0:
            continue
        vs = load(root, mode, ms, g, s)
        series[mode, ms, g] = vs
        wall, cpu, rss = zip(
            *(v for k, v in times.items() if k[:5] == (mode, ms, n, g, s))
        )
        print(
            mode,
            ms,
            n,
            g,
            len(vs),
            *(
                round(x, 3)
                for x in (min(wall), median(wall), max(wall), median(cpu), max(rss))
            ),
        )
    diff = []
    for ms in durations:
        for k, r in series["exact", ms, 0].items():
            b = series["sample", ms, 1024][k]
            check(abs(b["dps"] - r["dps"]) <= 5 * b["se"] + 1e-7, (k, ms, r, b))
            diff.append(abs(b["dps"] / r["dps"] - 1) * 100)
    print(
        "exact cases", len(diff), "mean_abs_pct", mean(diff), "max_abs_pct", max(diff)
    )
    short = series["paired", 120000, 32]
    long = series["paired", 120000, 1024]
    for race in races:
        ds = [
            abs(r["gain_pct"] - short[k]["gain_pct"])
            for k, r in long.items()
            if k[-1] == race
        ]
        gain = [r["gain_pct"] for k, r in long.items() if k[-1] == race]
        se = [r["gain_se_pp"] for k, r in long.items() if k[-1] == race]
        print(
            race,
            "min_max_gain",
            min(gain),
            max(gain),
            "max_SE_pp",
            max(se),
            "mean_abs_pp",
            mean(ds),
            "max_abs_pp",
            max(ds),
        )


if __name__ == "__main__":
    if len(sys.argv) == 3:
        collect(str(Path(sys.argv[1]).resolve()), Path(sys.argv[2]))
        verify(Path(sys.argv[2]))
    else:
        verify(here / "runs")
