"""Check the frozen matched-gear comparisons and static scope."""

import csv
from itertools import product
from math import isclose, isfinite
from pathlib import Path
from statistics import median
import re

here = Path(__file__).resolve().parent


def read(name, sep=","):
    with (here / name).open() as fp:
        return list(csv.DictReader(fp, delimiter=sep))


def require(ok, label):
    if not ok:
        raise ValueError(label)


names = read("../racial-gaps/races.csv")
new = {r["race"]: int(r["m70"]) for r in names if r["group"] in ("reuse", "constant")}
text = (here.parents[4] / "standalone/retail-formulas/fury/profile.rs").read_text()
section = text.split("pub const RACES:", 1)[1].split("];", 1)[0]
admitted = {k: int(i) for k, i in re.findall(r'\("(\w+)", (\d+)\)', section)}
require(
    len(admitted) == 14
    and len(new) == 6
    and {r["race"]: admitted[r["race"]] for r in names if r["race"] in admitted} == new,
    "new race IDs",
)
rows = read("scores.tsv", "\t")
index = {
    (r["control"], r["branch"], int(r["seed"]), int(r["groups"]), r["race"]): r
    for r in rows
}
require(len(rows) == len(index) == 96, "forecast count")
for actor, branch, (seed, n) in product(
    ("Elkardia", "Mid1", "Mid2"), ("Slayer", "Thane"), ((637401, 32), (1323457, 128))
):
    data = {}
    for race in [*new, "highmountain_tauren", "pandaren"]:
        r = index[actor, branch, seed, n, race]
        values = {k: float(v) for k, v in list(r.items())[5:]}
        require(
            all(isfinite(v) for v in values.values())
            and values["se"] >= 0
            and values["se_pp"] >= 0,
            "finite stats",
        )
        data[race] = values
    base = data["pandaren"]
    for race, stats in data.items():
        gain = 100 * (stats["dps"] / base["dps"] - 1)
        require(isclose(gain, stats["vs_pandaren_pct"], abs_tol=1e-10), "gain")
    for race in ("pandaren_horde", "pandaren_alliance"):
        require(
            data[race]["dps"] == base["dps"] and data[race]["se"] == base["se"],
            "Epicurean",
        )
    require(data["kul_tiran"] == data["highmountain_tauren"], "Brush It Off")
    require(data["dracthyr_horde"] == data["dracthyr_alliance"], "Dracthyr factions")
    require(
        isclose(data["dracthyr_horde"]["mastery"] - base["mastery"], 0.014), "Awakened"
    )
    require(
        isclose(data["kul_tiran"]["versatility"] - base["versatility"], 0.01),
        "Brush It Off versatility",
    )
    require(
        data["draenei"]["strength"] > data["kul_tiran"]["strength"] > base["strength"],
        "Heroic Presence",
    )

for race in sorted(new):
    gains = [
        float(r["vs_pandaren_pct"])
        for r in rows
        if r["race"] == race and int(r["groups"]) == 128
    ]
    print(race, f"{min(gains):.5f}..{max(gains):.5f}%")
runs = read("time.csv")
for workers in ("1", "2"):
    used = [r for r in runs if r["workers"] == workers]
    elapsed = [float(r["wall_s"]) for r in used]
    cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in used]
    peak = max(int(r["max_rss_kib"]) for r in used) / 1024
    require(len(used) == 3 and min(elapsed) > 0 and min(cpu) > 0 and peak > 0, "timing")
    print(
        workers,
        f"{min(elapsed):.3f}..{max(elapsed):.3f} s, median {median(elapsed):.3f} s, CPU {median(cpu):.3f} s, peak {peak:.2f} MiB",
    )
edits = read("mutations.csv")
require(
    [r["status"] for r in edits] == ["clean"] + 10 * ["killed"] + ["clean"], "mutations"
)
require(
    all(r["tests"] == "9" and r["exit"] == "101" and r["failed"] for r in edits[1:-1]),
    "mutation test inventory",
)
print("96 rows, 10 killed mutants")
