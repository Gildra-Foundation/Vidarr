"""Non-damage modifiers in stationary single-target DPS presets only."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

# Exact reviewed effects. Never generalise A_DUMMY to a harmless effect.
EFFECTS = {
    5199: (1291915,),  # smelting
    7720: (1293540,),  # resurrection
    18308: (1298505,),  # threat
    273084: (1291748,1291749),  # run and swim speed
}


def project(catalog, ident, engine, spec, slot, gear):
    from native_loot import passive_row
    item = deepcopy(catalog.items[ident])
    effects = item.pop("itemEffects",[])
    if (type(ident) is not int or ident not in EFFECTS or gear.get(slot)!=ident or item.get("procRate")
            or any(set(e)!={"buffId","buffName"} for e in effects)
            or tuple(e["buffId"] for e in effects)!=EFFECTS[ident]):
        raise ValueError("Unreviewed stationary effects")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    row = passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"]:
        raise ValueError("Wrong stationary slot")
    return row


TABLE = Path(__file__).with_name("native-stationary.json")
SHA256 = "03a857efcb2975865a1c2f3718c5f1d70a1b9056af0b619d906ae6a07e83c266"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed stationary data")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Changed simulator inputs")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    record = measurements().get((spec,ident,slot))
    if (type(ident) is not int or not record or engine!=("paladin" if spec=="paladin-retribution" else "spec")
            or digest(encounter)!=ENCOUNTER or record[0]!=digest(catalog.items[ident]) or record[2]!=digest(trial)):
        raise ValueError("Unverified stationary profile")
    row = project(catalog,ident,engine,spec,slot,gear)
    if digest(row)!=record[1]:
        raise ValueError("Changed stationary projection")
    return row,record[3]
