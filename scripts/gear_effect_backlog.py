"""Cross-reference outstanding Forever items with the pinned registry and raw spell effects.

This is an offline inventory only. No classification enables a combat projection.
"""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent/"forever-auction"))
from inventory import WOWSIMS, blob
from picker_effects import generate
from variants import CATALOG_SHA256, MarketCatalog

SPELLS = "sim/core/spelldata/spells_auto_gen.go"
MECHANICS = "sim/core/dbcenums/mechanics.go"
MECHANIC_AURAS = {"A_MECHANIC_DURATION_MOD", "A_MOD_MECHANIC_RESISTANCE", "A_MECHANIC_IMMUNITY"}


def parse(source, mechanics, wanted):
    kinds = {int(number):kind for kind, number in
             re.findall(r"^\s*(MECHANIC_\w+)\s+Mechanic = (\d+)$",mechanics,re.M)}
    result = {}
    for match in re.finditer(r"^\t\{ID: (\d+), (.*?)(?=^\t\{ID: |\Z)",source,re.M|re.S):
        ident = int(match[1])
        if ident not in wanted:
            continue
        if ident in result:
            raise ValueError("Duplicate spell definition")
        effects = []
        for line in match[2].splitlines():
            if not line.startswith("\t\t\t{ID: "):
                continue
            fields = dict(re.findall(r"(\w+): (?:dbcenums\.)?([\w.+-]+)",line))
            if int(fields["SpellID"]) != ident:
                raise ValueError("Wrong owning spell")
            effect = dict(type=fields.get("Type"), aura=fields.get("Aura"), points=float(fields.get("BasePoints",0)))
            if effect["aura"] in MECHANIC_AURAS:
                effect["mechanic"] = kinds[int(fields["Misc"])]
            effects.append(effect)
        if len(effects) != match[2].count("SpellID: "):
            raise ValueError(f"Unparsed spell rows for {ident}")
        result[ident] = effects
    return result


def group(effects, spells):
    if not effects:
        return "no-item-effects"
    if any(e["buffId"] not in spells for e in effects):
        return "missing-spell"
    if any("onUse" in e for e in effects):
        return "on-use"
    if len(effects) > 1:
        return "multiple"
    rows = spells[effects[0]["buffId"]]
    if not rows or any(e["type"]!="E_APPLY_AURA" for e in rows):
        return "other"
    auras = {e["aura"] for e in rows}
    if auras <= MECHANIC_AURAS:
        return "mechanic-aura"
    if auras <= {"A_SAFE_FALL","A_MOD_STEALTH_DETECT","A_MOD_STEALTH_LEVEL","A_MOD_WATER_BREATHING"}:
        return "movement-or-stealth"
    return "other"


def audit(database, wowsims, bundle, remaining):
    catalog = MarketCatalog.load(database)
    missing = set(generate(bundle,database)["unverified"])
    with remaining.open(encoding="utf-8-sig") as file:
        rows = list(csv.reader(file,delimiter=";"))[1:]
    ids = {int(r[0]) for r in rows}
    if not rows or len(rows)!=len(ids):
        raise ValueError("Missing or repeated items")
    source = blob(wowsims,WOWSIMS,SPELLS)
    mechanics = blob(wowsims,WOWSIMS,MECHANICS)
    wanted = {e["buffId"] for i in ids for e in catalog.items[i].get("itemEffects",[])}
    spells = parse(source,mechanics,wanted)
    items = []
    for value, name, _, handler, codes in rows:
        ident = int(value)
        item = catalog.items[ident]
        effects = item.get("itemEffects",[])
        expected = ("Нет записей itemEffects" if not effects else
                    "Обработчик не зарегистрирован" if ident in missing else "Есть обработчик")
        if (handler!=expected or item["name"]!=name or
                codes!=" | ".join(str(e["buffId"]) for e in effects)):
            raise ValueError(f"Different catalog or registry for {ident}")
        items.append(dict(id=ident, name=name, registry=handler, group=group(effects,spells),
                          setId=item.get("setId"), effects=[dict(id=e["buffId"], name=e.get("buffName"),
                          onUse="onUse" in e, rows=spells.get(e["buffId"])) for e in effects]))
    return dict(revision=WOWSIMS, catalog=CATALOG_SHA256,
                sources={k:hashlib.sha256(v.encode()).hexdigest() for k,v in ((SPELLS,source),(MECHANICS,mechanics))},
                total=len(items), registry=Counter(r["registry"] for r in items),
                unregistered=Counter(r["group"] for r in items if r["id"] in missing), items=items)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","wowsims","bundle","remaining"):
        parser.add_argument("--"+key,type=Path,required=True)
    print(json.dumps(audit(**vars(parser.parse_args())),ensure_ascii=False,indent=2))
