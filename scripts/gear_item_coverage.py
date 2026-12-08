"""Export reviewed ForeverSims examples per dungeon item from audited inputs."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from gear_acceptance import RAIDS, evaluate

TARGETS = {
    1: "Зверь",
    2: "Демон",
    3: "Дракон",
    4: "Элементаль",
    6: "Гуманоид",
    8: "Нежить",
}
REASONS = {
    "Weapon or ranged slot": "Оружие или дальний бой",
    "Conditional effect or set": "Условный эффект или комплект",
    "StatBonusArmor has no verified market conversion for spec": "Дополнительная броня",
    "StatSpellPiercing has no verified market conversion for spec": "Пробивание заклинаниями",
}


def reason(code, item):
    if code == "Extra scaling effects":
        extra = set(item["scalingOptions"]["0"]) - {"ilvl", "stats", "randPropPoints"}
        if extra == {"hp5"}:
            return "Восстановление здоровья за 5 секунд"
        if extra == {"weaponSkills"}:
            return "Навык владения оружием"
        raise ValueError(f"Unknown scaling for {item['id']}")
    return REASONS[code]


def text(value):
    if value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(root, database):
    audit = evaluate(root)
    for check in ("dungeons", "nativeVectors", "armorControls", "creatureControls"):
        if audit["checks"][check] != "pass":
            raise ValueError(f"Unverified evidence for {check}")

    def read(key):
        raw = (root / (key + ".json")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != audit["sha256"][key]:
            raise ValueError(f"Changed evidence for {key}")
        return json.loads(raw)

    base = read("replay-final/native-drops")
    data = database.read_bytes()
    if hashlib.sha256(data).hexdigest() != base["catalog"]:
        raise ValueError("Unexpected item catalog")
    items = {r["id"]: r for r in json.loads(data)["items"]}
    routes = defaultdict(list)
    for slug, zone in read("verified-loot")["sources"].items():
        if slug not in RAIDS:
            for d in zone["drops"]:
                routes[d["id"]].append(f"{zone['name']} / {d['boss']} ({d['npcId']})")
    controls = defaultdict(list)
    for r in base["rows"]:
        controls[r["id"]].append(f"{r['spec']} / {r['slot']} / {r['race']}")
    for r in read("forever-armor-audit")["rows"]:
        if "probe" in r:
            controls[r["id"]].append(f"{r['spec']} / {r['slot']} / броня")
    for spec, ident, slot, target in read("native-mobs")["placements"]:
        controls[ident].append(f"{spec} / {slot} / {TARGETS[target]}")
    if not controls.keys() <= routes.keys():
        raise ValueError("Check without a dungeon source")
    rows = []
    for ident, sources in sorted(routes.items()):
        item = items[ident]
        examples = sorted(controls.get(ident, []))
        why = "" if examples else reason(base["excluded"][str(ident)], item)
        rows.append(
            [
                ident,
                text(item["name"]),
                text(" | ".join(sorted(sources))),
                len(examples),
                " | ".join(examples),
                why,
            ]
        )
    with (root / "forever-coverage.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(
            [
                "ID",
                "Предмет",
                "Подземелье / босс (NPC)",
                "Число проверок",
                "Проверенные примеры ForeverSims",
                "Причина отсутствия проверки",
            ]
        )
        writer.writerows(rows)
    print(len(rows), Counter(r[-1] or "Проверено" for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    export(args.reports, args.database)
