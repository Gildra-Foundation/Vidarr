"""Verify the M70 input facts and matched score identities saved beside this file."""

import csv
from itertools import product
from math import isclose, isfinite
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parent


def read(name, sep=","):
    with (root / name).open() as source:
        return list(csv.DictReader(source, delimiter=sep))


races = read("../racial-gaps/races.csv")
[elf] = [r for r in races if r["race"] == "night_elf"]
assert [elf[k] for k in ("m70", "client", "faction", "base81", "base90", "reviewed_spells")] == [
    "4", "4", "alliance", "190", "618", "154748"
]
effects = {(int(r["spell"]), int(r["number"])): r for r in read("../racial-gaps/effects.csv")}
for spell, aura, opposite in [(154796, 290, 154797), (154797, 193, 154796)]:
    first, second = effects[spell, 1], effects[spell, 2]
    assert (int(first["aura"]), float(first["base"])) == (aura, 1)
    assert (second["type"], int(second["trigger"])) == ("203", opposite)

rows = read("scores.tsv", "\t")
assert len(rows) == 48
for name, branch, (seed, groups) in product(
    ("Elkardia", "Mid1", "Mid2"), ("Thane", "Slayer"), ((2674001, 32), (2674002, 128))
):
    sample = {
        row["race"]: row for row in rows
        if (row["control"], row["branch"], int(row["seed"]), int(row["groups"])) == (name, branch, seed, groups)
    }
    day, night = sample["night_elf_day"], sample["night_elf_night"]
    for row, same in [(day, sample["blood_elf"]), (night, sample["goblin"])]:
        for field in ("strength", "attack_power", "crit", "attack_haste", "dps", "se"):
            assert row[field] == same[field] and 0 < float(row[field]) < float("inf")
    assert day["strength"] == night["strength"] and day["attack_power"] == night["attack_power"]
    assert isclose(float(day["crit"]) - float(night["crit"]), 0.01, abs_tol=1e-14)
    assert isclose(float(day["attack_haste"]) / float(night["attack_haste"]), 1.01, abs_tol=1e-14)
    gain = (float(night["dps"]) / float(day["dps"]) - 1) * 100
    assert gain and isclose(gain, float(night["vs_day_pct"]), abs_tol=1e-10)
    se = float(night["se_pp"])
    assert isfinite(se) and se > 0
    if groups == 128:
        print(name, branch, f'{float(day["dps"]):.2f} {float(night["dps"]):.2f} {gain:+.3f} {se:.3f}')
times = read("time.csv")
assert len(times) == 6
for count in ("1", "2"):
    runs = [r for r in times if r["workers"] == count]
    assert len(runs) == 3
    walls = [float(r["wall_s"]) for r in runs]
    cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in runs]
    print(count, "wall min/median/max", min(walls), median(walls), max(walls),
          "cpu median", median(cpu), "rss max", max(int(r["max_rss_kib"]) for r in runs))
mutants = read("mutations.csv")
assert len(mutants) == 12 and len({row["mutation"] for row in mutants}) == 12
assert [r["status"] for r in mutants] == ["clean"] + ["killed"] * 10 + ["clean"]
assert all(r["failed"] and r["exit"] == "101" for r in mutants[1:-1])
