"""Generate class eligibility and positive stat IDs for both dungeon loot views.

Run with WoWSims/forever b493565a7fd2627997bb742643b360eb11ef4d6d
assets/database/{db,leftover_db}.json and wago.tools/db2/Item/csv?build=1.60.1.70862.
"""
import csv
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from player_gear import RULES, PlayerGear

root = Path(__file__).resolve().parents[2] / "apps/web/components/wow/forever"
paths = list(map(Path, sys.argv[1:]))
if [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths] != [
    "46809bdbf6b220fc0ceef929222374082b16c48b3de92b9b9a7138fd1de7739d",
    "9949d01f71ca59028cd80359359febb061541f2d953d20d133922b6c8bfa342f",
    "2b54cb5e2ce34b95cf6509fa7f490497ac2f4ffc88d0165bfea85723fa5a437e",
]:
    raise ValueError("Check input revisions before regenerating dungeon gear")

equipment = json.loads((root / "dungeonEquipment.json").read_text())
ids = {row["id"] for rows in equipment.values() for row in rows}
profiles = [
    SimpleNamespace(rules=RULES["classes"][spec["className"]], dual_wield=spec["dualWield"],
                    professions=set(), faction=0)
    for spec in RULES["specs"].values()
]
gear = {}
for path in paths[:2]:
    for item in json.loads(path.read_text())["items"]:
        key = item["id"]
        if key not in ids or key in gear:
            continue
        classes = sorted({p.rules["id"] for p in profiles if PlayerGear.eligible_slots(p, item)})
        stats = item["scalingOptions"]["0"].get("stats", {})
        gear[key] = dict(classes=classes, stats=sorted(int(k) for k, v in stats.items() if v > 0))

with paths[2].open() as source:
    for row in csv.DictReader(source):
        key = int(row["ID"])
        if key not in ids or key in gear:
            continue
        kind, sub = int(row["ClassID"]), int(row["SubclassID"])
        if (kind, sub) in ((6, 2), (6, 3), (11, 2), (11, 3)):
            weapons = {1, 2} if sub == 2 else {3}
            allowed = [p for p in profiles if weapons.intersection(p.rules["ranged"])]
        elif (kind, sub) in ((1, 0), (4, 1)):  # bags and cloth
            allowed = profiles
        else:
            raise ValueError(row)
        gear[key] = dict(classes=sorted({p.rules["id"] for p in allowed}), stats=[], general=True)
if ids != gear.keys() or any(not v["classes"] for v in gear.values()):
    raise ValueError("Incomplete eligibility")
(root / "dungeonGear.json").write_text("{\n" + ",\n".join(
    f'  "{key}": {json.dumps(value)}' for key, value in sorted(gear.items())
) + "\n}\n")
