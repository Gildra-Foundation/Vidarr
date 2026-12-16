"""Combat data is versioned independently of the evidence for who drops an item."""
import hashlib
import json

# WoWSims incorporates server hotfix 114977 in this database, including db.bin.
REVISION = "46289988c07ec4f7b09694f5c16fa6eea0ba82f7"
DIGEST = "f0c3fbb56720ca66f144abb8e6e1a04f1dc887eb45e93a114b3b69268be92504"
URL = f"https://raw.githubusercontent.com/wowsims/forever/{REVISION}/assets/database/db.json"


def combat_items(raw):
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Unexpected Forever raid database")
    return {i["id"]: i for i in json.loads(raw)["items"]}


def refresh(groups, records):
    result = {}
    for group, rows in groups.items():
        result[group] = []
        for row in rows:
            current = records[row["id"]]
            if any(row.get(k) != current.get(k) for k in ("name", "type", "setId", "quality", "reqLvl")):
                raise ValueError(f"Raid identity changed: {row['id']}")
            # Drop sources are audited separately in raid-proof.json.
            result[group].append({k: v for k, v in current.items() if k != "sources"})
    return result
