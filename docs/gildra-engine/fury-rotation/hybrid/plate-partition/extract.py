"""Reconstruct the archived offers from a stat-only intake in audit mode."""

import csv
import json
from pathlib import Path
import subprocess
import sys

RUNS = Path(__file__).resolve().parents[1] / "market-retry/runs"
SLOTS = ("head", "chest")
PINNED = [{"head": [22, 50, 21, 23, 0, 0], "chest": [22, 66, 23, 21, 0, 0]}, {}, {}]


def require(test, label):
    if not test:
        raise ValueError(label)


def rows(case):
    (plate,) = (RUNS / case).glob("plate-*.json")
    records = json.loads(plate.read_bytes())
    require(len(records) == 42, case)
    return records


def stats6(values):
    strength, armor, crit, haste, mastery, vers = values
    return strength, armor, 0, crit, haste, mastery, vers


def extract(root):
    records = rows("pinned")
    if len(sys.argv) == 3:
        jobs = [
            f"{a['snapshot']}/{a['realm']}/{a['budget']}"
            for a in (r["audit"] for r in records[::3])
        ]
        subprocess.run(
            [
                sys.argv[2],
                "audit",
                "../retail-market/data",
                "../../apps/web/tests/auction/completion/fixtures",
                "../fury-poc/hero.simc",
                "1",
                "1",
                "634577",
                "4096",
                root,
                "--exclude-omnium",
                "--also",
                "../fury-poc/inputs/MID1.simc",
                "--also",
                "../fury-poc/inputs/MID2.simc",
                "--memory-mib",
                "160",
                *jobs,
            ],
            check=True,
        )
    with open("data/stock_items.tsv") as data:
        next(data)
        for row in csv.DictReader(data, delimiter="\t"):
            for j in (1, 2):
                if row["profile"] == f"MID{j}_Warrior_Fury" and row["slot"] in SLOTS:
                    PINNED[j][row["slot"]] = [
                        int(row[k])
                        for k in ("Str", "Armor", "Crit", "Haste", "Mastery", "Vers")
                    ]
    changed = rows("equipped")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(
        "case job refine index head chest strength armor bonus crit haste mastery vers".split()
    )
    for i, base in enumerate(records):
        folder = root / str(i)
        for key in ["frozen", "actor", "audit"]:
            require(
                json.loads((folder / f"{key}.json").read_bytes()) == base[key], (i, key)
            )
        offers = {}
        with (folder / "lots.jsonl").open() as f:
            for line in f:
                if '"head"' not in line and '"chest"' not in line:
                    continue
                lot, _, price, qty, _, slot, plain = json.loads(line)
                require(
                    lot not in offers and qty >= 1 and price > 0 and slot in SLOTS, i
                )
                offers[lot] = price, slot, stats6(plain["stats"])
        for case, record in [("pinned", base), ("equipped", changed[i])]:
            for field in ("snapshot", "realm", "budget", "digest"):
                require(record["audit"][field] == base["audit"][field], (i, field))
            actor = record["actor"]
            owned = PINNED[i % 3].copy()
            for item in actor.get("owned_variants", []):
                require(item["slot"] in SLOTS, item)
                owned[item["slot"]] = item["plain"]["stats"]
            baseline = actor["equipped_stats"][0]
            options = [
                dict(index=0, lots=[0, 0], price=0),
                *record["frozen"]["predictions"],
            ]
            require(len(options) == 6 and len({o["index"] for o in options}) == 6, i)
            for option in options:
                total = 0
                vector = baseline
                for slot, lot in zip(SLOTS, option["lots"], strict=True):
                    if lot:
                        cost, name, row = offers[lot]
                        require(name == slot, (i, lot))
                        total += cost
                        vector = [
                            a - b + c
                            for a, b, c in zip(
                                vector, stats6(owned[slot]), row, strict=True
                            )
                        ]
                require(
                    total == option["price"] and total <= base["audit"]["budget"], i
                )
                require(list(map(int, vector)) == vector and len(vector) == 7, vector)
                writer.writerow(
                    [
                        case,
                        i,
                        int("refined" in record),
                        option["index"],
                        *option["lots"],
                        *map(int, vector),
                    ]
                )


if __name__ == "__main__":
    extract(Path(sys.argv[1]))
