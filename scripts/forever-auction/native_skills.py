"""One reviewed skill modifier per item, evaluated on an exact ForeverSims preset."""
from copy import copy, deepcopy

from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_hands import translate
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

FERAL = {9414,280016}
RANGED_HIT = {17754,22207}
SKILLS = {18505:(9,"Dagger"),280026:(11,"Bow"),280068:(10,"Fist Weapon")}
ITEMS = FERAL | RANGED_HIT | SKILLS.keys()


def project(catalog, ident, engine, spec, slot, gear):
    from native_loot import engine_id, passive_row
    if type(ident) is not int or ident not in ITEMS or gear.get(slot)!=ident:
        raise ValueError("Unexpected skill placement")
    item = deepcopy(catalog.items[ident])
    if ident in SKILLS:
        code, name = SKILLS[ident]
        if item["scalingOptions"]["0"].pop("weaponSkills",None)!=[dict(skill=code,value=1)]:
            raise ValueError("Unexpected skill amount")
    else:
        index = 37 if ident in FERAL else 24
        if item.pop("pseudoStats",None)!=[int(i==index) for i in range(40)]:
            raise ValueError("Unexpected percentage or form bonus")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    if slot in ("main_hand","off_hand"):
        row = translate(plain,ident,engine,engine_id(engine,ident))
    else:
        row = passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"]:
        raise ValueError("Wrong skill slot")
    if ident in SKILLS:
        row["effects"] = [f"Increased {name} +1"]
    elif ident in RANGED_HIT and engine=="spec":
        row["stats"]["rangedHit"] = 1
    # The dedicated Retribution engine has no ranged attacks. Feral combat
    # skill only applies in cat/bear form. Neither is a general hit bonus.
    return row


TABLE = Path(__file__).with_name("native-skills.json")
SHA256 = "6b63100804a53030d17fbe05bf100a704bc956a06607f2c28e8b447a50bcc2f1"


def decode(raw):
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Unexpected skill measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in (REVISIONS | {"encounter":ENCOUNTER,"patch":PATCH}).items()):
        raise ValueError("Different skill revisions")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


@lru_cache(maxsize=1)
def measurements():
    return decode(TABLE.read_bytes())


def checked_row(catalog, spec, engine, gear, slot, trial, encounter):
    if digest(encounter)!=ENCOUNTER:
        raise ValueError("Unverified skill encounter")
    ident = gear[slot]
    record = measurements().get((spec,ident,slot))
    if (type(ident) is not int or not record or record[:2]!=[digest(catalog.items[ident]),digest(trial)]
            or engine!=("paladin" if spec=="paladin-retribution" else "spec")):
        raise ValueError("Unverified skill placement")
    row = project(catalog,ident,engine,spec,slot,gear)
    if digest(row)!=record[2]:
        raise ValueError("Different skill conversion")
    return row,record[3]
