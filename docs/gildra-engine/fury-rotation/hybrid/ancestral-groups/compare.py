"""Paired benefit at independent budgets, using a fixed 1024-group reference."""

from pathlib import Path
import csv
from itertools import product
from math import hypot, isfinite
from statistics import median, mean
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "ancestral-control"))
from control import load, check, races

counts = (32, 128, 512, 1024)


def plan():
    for run in range(3):
        for i in range(len(counts)):
            yield run, counts[(i + run) % len(counts)], 2692479 + run * 100 + i


def collect(binary, dest):
    sys.path.insert(0, str(Path.cwd()))
    from measure_hybrid_scaling import measure, PARAMS

    dest.mkdir()
    with (dest / "times.csv").open("x") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["run", "groups", "seed", *PARAMS])
        for run, groups, seed in plan():
            part = dest / str(run)
            part.mkdir(exist_ok=True)
            data, cost = measure(
                [binary, "paired", "4", "120000", str(groups), str(seed)]
            )
            (part / f"paired-120000-{groups}.csv").write_bytes(data)
            out.writerow([run, groups, seed, *(cost[k] for k in PARAMS)])
            f.flush()


def verify(root):
    ref = load(here.parent / "ancestral-control/runs", "paired", 120000, 1024, 1692481)
    with (root / "times.csv").open() as f:
        times = list(csv.DictReader(f))
    check(
        [tuple(int(x) for x in list(r.values())[:3]) for r in times] == list(plan()),
        "schedule",
    )
    rows = {}
    for run, g, s in plan():
        rows[run, g] = load(root / str(run), "paired", 120000, g, s)
    print(
        "groups race n mean_abs_pp max_abs_pp mean_SE_pp max_standardized_delta median_wall_s median_cpu_s peak_MiB"
    )
    flags = []
    for g, race in product(counts, races):
        vals = []
        for run in range(3):
            for k, base in ref.items():
                if k[2] != race:
                    continue
                row = rows[run, g][k]
                diff = abs(row["gain_pct"] - base["gain_pct"])
                se = row["gain_se_pp"]
                vals.append((diff, se, diff / hypot(se, base["gain_se_pp"])))
                if vals[-1][-1] >= 6:
                    flags.append((run, g, k))
        delta, ses, z = zip(*vals)
        check(len(vals) == 18 and all(map(isfinite, z)), (g, race, z))
        wall, cpu, rss = zip(
            *[
                (
                    float(t["wall_s"]),
                    float(t["user_s"]) + float(t["sys_s"]),
                    int(t["max_rss_kib"]) / 1024,
                )
                for t in times
                if int(t["groups"]) == g
            ]
        )
        check(all(isfinite(x) and x > 0 for x in wall + cpu + rss), g)
        print(
            g,
            race,
            len(vals),
            *(
                round(v, 5)
                for v in (
                    mean(delta),
                    max(delta),
                    mean(ses),
                    max(z),
                    median(wall),
                    median(cpu),
                    max(rss),
                )
            ),
        )

    # A rare end-of-window decision can be absent at small group counts.
    print("FAILED_6SE", flags)
    check(flags == [(0, 32, ("Elkardia", "Thane", race)) for race in races], flags)
    print("window race groups gain_pct se_pp")
    for ms in (119749, 120000):
        for g, seed in [(32, 2692479), (1024, 1692481), (4096, 3692481)]:
            if ms == 120000 and g != 4096:
                batch = rows[0, 32] if g == 32 else ref
            else:
                batch = load(root / "edge", "paired", ms, g, seed)
            for race in races:
                row = batch["Elkardia", "Thane", race]
                print(ms, race, g, row["gain_pct"], row["gain_se_pp"])


if __name__ == "__main__":
    if len(sys.argv) == 3:
        collect(str(Path(sys.argv[1]).resolve()), Path(sys.argv[2]))
        from subprocess import run

        edge = Path(sys.argv[2]) / "edge"
        edge.mkdir()
        for g, s in [(32, 2692479), (1024, 1692481), (4096, 3692481)]:
            for ms in ([119749, 120000] if g == 4096 else [119749]):
                with (edge / f"paired-{ms}-{g}.csv").open("xb") as f:
                    run(
                        [sys.argv[1], "paired", "4", str(ms), str(g), str(s)],
                        stdout=f,
                        check=True,
                    )
        verify(Path(sys.argv[2]))
    else:
        verify(here / "runs")
