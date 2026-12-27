"""Cross-check Jade Warlord allocations against local DB2 and Armory data."""

import argparse
from hashlib import sha256
import json
from math import floor
import subprocess

from .fury90_import import archive
from .market_equipment import ROOT

CLIENTS = (
    "12.1.0.69497",
    "12.1.0.69587",
    "12.1.5.70077",
    "12.1.5.70575",
    "12.1.5.70783",
)
CATALOG = ROOT / "docs/gildra-engine/fury90-jade-data.json"
REWARDS = ROOT / "apps/web/data/wow/gear-farm-rewards.json"
# These are examples of equivalent same-slot allocations. The archive has
# no original-item modifier. Even the helm has multiple exact matches.
PIECES = {
    "head": (271456, 1, (251229, 178773)),
    "shoulders": (271454, 3, (239037,)),
    "chest": (271459, 5, (193753,)),
    "legs": (271455, 7, (268224,)),
    "hands": (271457, 10, (272257,)),
}
STAT_IDS = (32, 36, 49, 40)
ARMORY = ("CRIT_RATING", "HASTE_RATING", "MASTERY_RATING", "VERSATILITY")


def fetch():
    ids = {i for base, _, examples in PIECES.values() for i in (base, *examples)}
    sql = f"""
BEGIN READ ONLY;
SET LOCAL statement_timeout='15s';
SELECT json_build_array(b.version,r.table_name,r.source_artifact_id,r.row_id,r.payload)
FROM catalog_db2_rows r JOIN game_builds b ON b.id=r.build_id
WHERE b.product_id=1 AND b.version IN ({','.join(map(repr,CLIENTS))}) AND r.locale='en_US'
AND r.table_name IN ('Item','ItemSparse') AND r.row_id IN ({','.join(map(str,sorted(ids)))});
COMMIT;
"""
    output = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "gildra-postgres-1",
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "gildra",
            "-d",
            "gildra",
        ],
        input=sql,
        text=True,
        capture_output=True,
        check=True,
    )
    records = {b: {} for b in CLIENTS}
    sources = {b: {} for b in CLIENTS}
    for build, table, source, key, row in map(json.loads, output.stdout.splitlines()):
        if not source or sources[build].setdefault(table, source) != source:
            raise ValueError("ambiguous DB2 source")
        record = records[build].setdefault(str(key), {})
        if table in record:
            raise ValueError("duplicate DB2 row")
        if table == "Item":
            record[table] = [
                int(row[k]) for k in ("ClassID", "SubclassID", "InventoryType")
            ]
        else:
            if any(float(row[f"StatPercentageOfSocket_{i}"]) for i in range(10)):
                raise ValueError("unverified socket scaling")
            record[table] = [
                int(row["ItemSet"]),
                [
                    [
                        int(row[f"StatModifier_bonusStat_{i}"]),
                        int(row[f"StatPercentEditor_{i}"]),
                    ]
                    for i in range(10)
                    if int(row[f"StatPercentEditor_{i}"])
                ],
            ]
    first = records[CLIENTS[0]]
    if any(v != first for v in records.values()) or set(map(int, first)) != ids:
        raise ValueError("incomplete or inconsistent DB2 rows")
    return dict(sources=sources, rows=first)


def projected(row, inventory, tier, level, scale):
    itemset, pairs = row["ItemSparse"]
    allocations = dict(pairs)
    if (
        row["Item"] != [4, 4, inventory]
        or itemset != (2067 if tier else 0)
        or allocations.pop(74, None) != 5259
        or allocations.pop(7, None) != 7889
        or len(pairs) != 4
        or len(allocations) != 2
        or not allocations.keys() <= set(STAT_IDS)
        or sum(allocations.values()) != 7000
    ):
        raise ValueError("unexpected armor allocation")
    points = scale["tables"]["RandPropPoints"][level - 1]
    mult = scale["gameTables"]["CombatRatingsMultByILvl"][level - 1]
    if points["ID"] != level or mult["Item Level"] != level:
        raise ValueError("scaling index mismatch")
    budget = (
        points["EpicF_1" if inventory in (3, 10) else "EpicF_0"]
        * mult["Armor Multiplier"]
    )
    return [floor(allocations.get(i, 0) * budget / 10000 + 0.5) for i in STAT_IDS]


def evidence(items, verify_catalog=False):
    raw = CATALOG.read_bytes()
    if (
        sha256(raw).hexdigest()
        != "4cef035cb233ce436f8554967e6bdcd9acbd1d0492b09e8015156cc9d91c485a"
    ):
        raise ValueError("unverified DB2 extract")
    catalog = json.loads(raw)
    if verify_catalog and fetch() != catalog:
        raise ValueError("DB2 evidence changed")
    raw = REWARDS.read_bytes()
    if (
        sha256(raw).hexdigest()
        != "f7ec0c96424ace3279380e96a81de7a7e84f80560da9850d4687fbfe6e23f8d0"
    ):
        raise ValueError("changed scaling tables")
    scale = json.loads(raw)
    result = {}
    for slot, (base, inventory, examples) in PIECES.items():
        item = items[slot]
        if (
            item["item"]["id"] != base
            or item["set"]["item_set"]["id"] != 2067
            or item["quality"]["type"] != "EPIC"
            or item.get("sockets")
            or item.get("enchantments")
            or item.get("modifiers")
        ):
            raise ValueError("unverified Jade Warlord piece")
        stats = {
            v["type"]["type"]: v["value"]
            for v in item["stats"]
            if not v.get("is_negated")
        }
        level = item["level"]["value"]
        mult = scale["gameTables"]["StaminaMultByILvl"][level - 1]
        points = scale["tables"]["RandPropPoints"][level - 1]
        points = points["EpicF_1" if inventory in (3, 10) else "EpicF_0"]
        if (
            mult["Item Level"] != level
            or stats["STRENGTH"] != floor(points * 0.5259 + 0.5)
            or stats["STAMINA"]
            != floor(points * 0.7889 * mult["Armor Multiplier"] + 0.5)
        ):
            raise ValueError("Armory strength or stamina changed")
        armory = [stats.get(k, 0) for k in ARMORY]

        def ratings(i):
            return projected(
                catalog["rows"][str(i)],
                inventory,
                i == base,
                level,
                scale,
            )

        native = ratings(base)
        if native == armory or any(ratings(i) != armory for i in examples):
            raise ValueError("unverified rating discrepancy")
        result[slot] = dict(armory=armory, simc=native)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-catalog", action="store_true")
    print(
        json.dumps(evidence(archive()[1], parser.parse_args().verify_catalog), indent=2)
    )
