"""Export reviewed ForeverSims examples per dungeon item from audited inputs."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from gear_acceptance import RAIDS, evaluate
from gear_area_audit import placements

TARGETS = {
    1: "Зверь",
    2: "Демон",
    3: "Дракон",
    4: "Элементаль",
    6: "Гуманоид",
    8: "Нежить",
}
REASONS = {
    "Unverified off-hand": "Не подтверждены характеристики левой руки",
    "Unsupported slot type": "Тип предмета не поддержан",
    "StatExpertiseRating has no verified market conversion for spec": "Рейтинг мастерства",
    "Conditional effect or set": "Условный эффект или комплект",
    "StatBonusArmor has no verified market conversion for spec": "Дополнительная броня",
    "StatSpellPiercing has no verified market conversion for spec": "Пробивание заклинаниями",
}


def reason(code, item):
    if code == "Additional item effects":
        if item.get("itemEffects"):
            return "Особый эффект предмета"
        if item.get("mobTypes"):
            return "Бонус против типа цели в последних трёх слотах"
        if item.get("spellSchool"):
            return "Школа урона"
        if item.get("setId"):
            return "Бонус комплекта в последних трёх слотах"
        raise ValueError(f"Unknown effect for {item['id']}")
    if code in ("Additional scaling effects", "Extra scaling effects"):
        extra = set(item["scalingOptions"]["0"]) - {"ilvl", "stats", "randPropPoints"}
        if code == "Additional scaling effects":
            extra -= {"weaponDamageMin", "weaponDamageMax", "unroundedDps"}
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


def export(root, database, area_sets=None):
    audit = evaluate(root)
    for check in (
        "dungeons", "nativeVectors", "armorControls", "creatureControls",
        "handControls", "hordeControls", "conditionalControls", "handArmor",
    ):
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
    for spec, ident, slot, target, _ in read("native-creature-slots")["placements"]:
        controls[ident].append(f"{spec} / {slot} / {TARGETS[target]}")
    for spec, ident, slot, _ in read("inventory-armor/native-hand-armor")["placements"]:
        controls[ident].append(f"{spec} / {slot} / броня")
    excluded = read("forever-hands")["excluded"]
    for key in ("native-hands", "native-horde"):
        table = read(key)
        for spec, ident, slot, _ in table["placements"]:
            race = table["controls"][spec][1]
            controls[ident].append(f"{spec} / {slot} / {race}")
    if area_sets is not None:
        for r in placements(area_sets):
            if r["id"] not in routes or items[r["id"]].get("setId") != r["setId"]:
                raise ValueError("Missing or different dungeon set piece")
            controls[r["id"]].append(f"{r['spec']} / {r['slot']} / одна часть комплекта")
    if not controls.keys() <= routes.keys():
        raise ValueError("Check without a dungeon source")
    rows = []
    for ident, sources in sorted(routes.items()):
        item = items[ident]
        examples = sorted(controls.get(ident, []))
        why = ""
        if not examples:
            code = base["excluded"][str(ident)]
            if code == "Weapon or ranged slot":
                code = excluded[str(ident)]
            why = reason(code, item)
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
    output = root if area_sets is None else area_sets
    with (output / "forever-coverage.csv").open(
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
    parser.add_argument("--area-sets", type=Path, help="Include both additional engine passes and write the CSV here")
    args = parser.parse_args()
    export(args.reports, args.database, args.area_sets)
