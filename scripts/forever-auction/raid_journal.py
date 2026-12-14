"""Rebuild Forever journal drops from reviewed evidence and the pinned WoWSims db.json."""
import hashlib
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
proof = json.loads((here / "raid-proof.json").read_text())
raids = json.loads((here / "raid-evidence.json").read_text())
raw = Path(sys.argv[1]).read_bytes()
digest = next(v for k, v in proof["hashes"].items() if k.endswith("/assets/database/db.json"))
if hashlib.sha256(raw).hexdigest() != digest:
    raise ValueError("Wrong Forever database revision")
items = {i["id"]: i for i in json.loads(raw)["items"]}


def inventory_slot(item):
    kind = item["type"]
    if kind == 13:
        return {5: 23, 7: 14}.get(item["weaponType"], {1: 21, 2: 13, 3: 22, 4: 17}[item["handType"]])
    if kind == 14:
        return {4: 25, 7: 28, 8: 28}.get(item["rangedWeaponType"], 15)
    return [0, 1, 2, 3, 16, 5, 9, 10, 6, 7, 8, 11, 12][kind]


result = {}
for slug, raid in proof["raids"].items():
    result[slug] = [
        {"boss": boss, "npcId": ids.get("creatureId"), "encounterId": ids.get("encounterId"),
         "items": [{"id": row["id"], "slot": inventory_slot(items[row["id"]])}
                   for row in data["rows"] if not row.get("excluded")]}
        for boss, data in raid["bosses"].items()
        for ids in [raids[slug]["identifiers"][boss]]
    ]
target = here.parents[1] / "apps/web/components/wow/forever/raids/drops.json"
target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
