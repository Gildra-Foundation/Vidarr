"""Verify the frozen dimensions, executable controls and resource samples."""

import csv
from itertools import product
from math import isfinite
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent


def read(name, sep=","):
    with (HERE / name).open() as stream:
        return list(csv.DictReader(stream, delimiter=sep))


def require(ok, label):
    if not ok:
        raise ValueError(label)


races = (
    "human dwarf tauren goblin blood_elf worgen pandaren highmountain_tauren".split()
)
scores = read("scores.tsv", "\t")
keys = ["level", "branch", "race", "seed", "groups"]
expected = {
    (level, branch, race, seed, n)
    for level, branch, race, (seed, n) in product(
        ("81", "90"),
        ("Slayer", "Thane"),
        races,
        [("642177", "32"), ("4378951", "128")],
    )
}
observed = {tuple(score[k] for k in keys) for score in scores}
require(expected == observed and len(observed) == len(scores) == 64, "matrix")
for score in scores:
    dps, se, gain, se_pp = (float(score[k]) for k in ("dps", "se", "gain_pp", "se_pp"))
    require(all(map(isfinite, (dps, se, gain, se_pp))), "finite")
    require(dps > 0 and se > 0 and se_pp >= 0, "bounds")
    if score["race"] == "human":
        require(gain == se_pp == 0, "baseline")
print("scores", len(scores))

edits = read("mutations.csv")
require(len({edit["mutation"] for edit in edits}) == len(edits) == 22, "mutants")
for i, edit in enumerate(edits):
    control = i in (0, len(edits) - 1)
    if control:
        require(edit["mutation"] == ("baseline" if i == 0 else "restored"), "control")
    require(edit["tests"] == "11", "tests")
    require(edit["status"] == ("clean" if control else "killed"), "status")
    require(edit["exit"] == ("0" if control else "101"), "exit")
    require(bool(edit["failed"]) != control, "failed")
for slot in ("main_hand", "off_hand"):
    copy = next(row for row in edits if row["mutation"] == "copy_" + slot)
    require(
        "arbitrary_subsets_reconstruct_every_slot_and_stat_column" in copy["failed"],
        "weapon identity",
    )
print("mutants caught", len(edits) - 2)

times = read("time.csv")
require(len(times) == 12, "timings")
print("route workers wall_median_s min_s max_s cpu_median_s peak_MiB")
for route, workers in product(["direct", "independent"], ["1", "2"]):
    group = [r for r in times if (r["route"], r["workers"]) == (route, workers)]
    require(sorted(r["trial"] for r in group) == ["0", "1", "2"], "replicates")
    wall = [float(r["wall_s"]) for r in group]
    cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in group]
    rss = [int(r["max_rss_kib"]) / 1024 for r in group]
    require(all(isfinite(t) and t > 0 for t in wall + cpu + rss), "counters")
    print(
        route,
        workers,
        *(
            f"{v:.3f}"
            for v in [median(wall), min(wall), max(wall), median(cpu), max(rss)]
        ),
    )
