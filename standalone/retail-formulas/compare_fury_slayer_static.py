"""Offline comparison of the frozen pre-item-effect Slayer controls."""

import csv
from math import hypot, isclose, isfinite
from pathlib import Path
from statistics import mean

from measure_fury_storm_horizon import require

ROOT = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/slayer-static"
)
KEY = ("race", "case", "armor", "rating")


def read(path, groups):
    with path.open(newline="") as src:
        reader = csv.DictReader(src, strict=True)
        rows = {}
        for r in reader:
            k = tuple(r[field] for field in KEY)
            require(None not in r and None not in r.values() and k not in rows, k)
            require(int(r["groups"]) == groups and r["seconds"] == "150", k)
            require(r["rating"] in ("0", "550") and r["armor"] in ("0", "1001"), k)
            for field in ("dps", "se"):
                r[field] = float(r[field])
                require(isfinite(r[field]) and r[field] > 0, k)
            rows[k] = r
    require(len(rows) == 46, path)
    return rows


def compare(folder=ROOT):
    rust = read(folder / "predictions.csv", 16384)
    sim = read(folder / "archive.csv", 5000)
    require(rust.keys() == sim.keys(), "unmatched inputs")
    dps = []
    gains = []
    combined = []
    pairs = []
    seeds = set()
    for key in rust:
        if key[-1] != "0":
            continue
        hi = (*key[:-1], "550")
        a, b = rust[key], rust[hi]
        x, y = sim[key], sim[hi]
        require(a["entries"] == b["entries"] and x["talents"] == y["talents"], key)
        require(
            a["seed"] == b["seed"]
            and a["seed"] not in seeds
            and x["seed"] != y["seed"],
            key,
        )
        seeds.add(a["seed"])
        for v, q in ((a, x), (b, y)):
            dps.append(100 * (v["dps"] / q["dps"] - 1))
            combined.append((v["dps"] - q["dps"]) / hypot(v["se"], q["se"]))
        ratio = y["dps"] / x["dps"]
        sim_gain = 100 * (ratio - 1)
        sim_se = 100 * hypot(y["se"], ratio * x["se"]) / x["dps"]
        gain = float(b["gain_pct"])
        se = float(b["gain_se_pp"])
        require(
            float(a["gain_pct"]) == float(a["gain_se_pp"]) == 0
            and isfinite(se)
            and se >= 0,
            key,
        )
        require(isclose(gain, 100 * (b["dps"] / a["dps"] - 1), abs_tol=1e-8), key)
        diff = gain - sim_gain
        gains.append(diff)
        pairs.append((key[:-1], gain, sim_gain, diff, diff / hypot(se, sim_se)))
    require(len(pairs) == 23, "missing control pair")
    for title, values in (
        ("relative DPS %", dps),
        ("DPS / combined SE", combined),
        ("gain pp", gains),
        ("gain / combined SE", [p[4] for p in pairs]),
    ):
        print(
            title,
            "mean, mean abs, max abs",
            mean(values),
            mean(map(abs, values)),
            max(map(abs, values)),
        )
    for row in sorted(pairs, key=lambda p: -abs(p[3])):
        print(*row)
    print("directions agree", sum((a > 0) == (b > 0) for _, a, b, _, _ in pairs))
    print("distinct archived seeds", len({r["seed"] for r in sim.values()}))


if __name__ == "__main__":
    compare()
