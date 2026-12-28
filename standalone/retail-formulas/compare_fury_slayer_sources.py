"""Offline diagnosis of the six previously disclosed M70 controls.

Only the original source predictions were sealed before reading these
component observations. The other clocks are sensitivity experiments.
"""

import argparse
import csv
from hashlib import sha256
from math import hypot, isclose, isfinite
from pathlib import Path
from statistics import mean

from compare_fury_slayer_plate import CASES, FROZEN, REPORT, rows
from measure_fury_storm_horizon import read, require
from measure_hybrid_scaling import PARAMS, measure

SOURCES = REPORT / "sources"
HASHES = {
    "predictions": "57f80290cd18d0cfd6182954d277f0e119c2fcda5286edf50d3e10278b53b6f1",
    "plate-m70": "324bc7792d8bcafbf085a0d7effe9a588da31f5d1492c82f2f1a27dff482415b",
    "jade-m70": "6b426dd74dbfddf0c65c49e182e7f7a15fc3b8e9a9f5e65bd52e608dd8ba2306",
}
DAMAGE = "auto rampage rb blood execute whirlwind charge odyn_dps slayer reap blade bolt gushing rend wounds bath_dot".split()
ODYN = "odyn_mh odyn_oh odyn_dot".split()
EXTRA = "odyn_ticks rage reck wild berserk".split()
MODES = (
    "predictions",
    "ms",
    "queue",
    "ms-queue",
    "response",
    "berserk",
    "async",
    "mean",
    "distributed",
)
TIMED = MODES[-3:]
FIELDS = ["timing", "workers", *PARAMS, "sha256"]


def run(binary, folder, modes=MODES):
    binary = binary.resolve(strict=True)
    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "runs.csv").open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for t in modes:
            command = [binary, "4"]
            if t != "predictions":
                command.append(t)
            raw, perf = measure(command)
            (folder / f"{t}.csv").write_bytes(raw)
            if t in TIMED:
                writer.writerow(
                    [t, 4, *(perf[k] for k in PARAMS), sha256(raw).hexdigest()]
                )
            print(t, perf, flush=True)


def controls(folder, prior):
    expected = rows(prior / "plate-reference.csv")
    observations = {}
    for name in ("plate", "jade"):
        with (folder / f"{name}-m70.csv").open(newline="") as f:
            for r in csv.DictReader(f):
                key = name, int(r.pop("extra", "0")), int(r.pop("main"))
                require(key not in observations and r.pop("pieces") == "0", key)
                x = {k: float(v) for k, v in r.items()}
                require(all(isfinite(v) and v >= 0 for v in x.values()), key)
                for k, v in expected[key].items():
                    if k != "groups":
                        require(x[k] == v, (key, k))
                observations[key] = x
    require(observations.keys() == expected.keys(), "archive coverage")
    return observations


def validate(x, b, key):
    require(set(x) == set(b).union(DAMAGE, ODYN, EXTRA), (key, "columns"))
    for k in "seconds seed groups strength armor crit haste mastery vers".split():
        require(x[k] == b[k], (key, k))
    require(
        min(x.values()) >= 0 and max(x[k] for k in ("reck", "wild", "berserk")) <= 100,
        (key, "range"),
    )
    for keys, total in [(DAMAGE, "dps"), (ODYN, "odyn_dps")]:
        require(isclose(sum(x[k] for k in keys), x[total], rel_tol=1e-10), (key, total))


def compare(mode, forecast, reference, base):
    errors, changes, zs = [], [], []
    wins = 0
    for case in CASES:
        a, b = [forecast[(*case, i)] for i in (0, 1)]
        x, y = [reference[(*case, i)] for i in (0, 1)]
        for i, (r, q) in enumerate(((a, x), (b, y))):
            key = (*case, i)
            validate(r, base[key], key)
            if mode == "predictions":
                require(all(r[k] == v for k, v in base[key].items()), (key, "baseline"))
            delta = r["dps"] - q["dps"]
            errors.append(abs(100 * delta / q["dps"]))
            zs.append(abs(delta / hypot(r["se"], q["se"])))
            if mode in ("predictions", "distributed"):
                print(
                    mode,
                    *key,
                    {
                        k: round(r[k] - q[k], 5)
                        for k in q
                        if k in r
                        and k not in ("seed", "se")
                        and (
                            k not in base[key] or k in ("rampages", "odyn_casts", "dps")
                        )
                    },
                )
        require(
            a["gain_pct"] == a["gain_se_pp"] == 0
            and isclose(b["gain_pct"], 100 * (b["dps"] / a["dps"] - 1)),
            case,
        )
        gain = 100 * (y["dps"] / x["dps"] - 1)
        changes.append(abs(b["gain_pct"] - gain))
        wins += (b["gain_pct"] > 0) == (gain > 0)
    print(
        mode,
        "mean/max DPS %",
        mean(errors),
        max(errors),
        "max SE units",
        max(zs),
        "mean/max gain pp",
        mean(changes),
        max(changes),
        "same winner",
        wins,
    )
    return mean(errors), max(errors), mean(changes), wins


def check(folder, prior=REPORT):
    require(
        sha256((prior / "plate.csv").read_bytes()).hexdigest() == FROZEN,
        "prior forecast",
    )
    for k, digest in HASHES.items():
        path = (folder if k == "predictions" else prior / "sources") / f"{k}.csv"
        require(sha256(path.read_bytes()).hexdigest() == digest, k)
    base = rows(prior / "plate.csv")
    ref = controls(prior / "sources", prior)
    for t, r in zip(TIMED, read(folder / "runs.csv", FIELDS), strict=True):
        require((r["timing"], r["workers"]) == (t, "4"), t)
        require(
            sha256((folder / f"{t}.csv").read_bytes()).hexdigest() == r["sha256"], t
        )
        wall, user, sys, rss = (float(r[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in (wall, user, sys, rss))
            and min(wall, user + sys, rss) > 0,
            t,
        )
        print(t, "wall CPU s, peak MiB", wall, user + sys, rss / 1024)
    return {t: compare(t, rows(folder / f"{t}.csv"), ref, base) for t in MODES}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--run", type=Path, nargs=2, metavar=("AUDIT_BINARY", "NEW_DIR"))
    task.add_argument("--check", type=Path, default=SOURCES)
    task.add_argument(
        "--retime", type=Path, nargs=2, metavar=("AUDIT_BINARY", "NEW_DIR")
    )
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    elif args.retime:
        run(*args.retime, modes=TIMED)
    else:
        check(args.check)
