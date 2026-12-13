"""Translate a complete level 60 preset for the zero-resistance piercing model."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from market_stats import INVENTORY
from native_hands import translate
from native_ranged import stat_row
from native_regen import REVISIONS
from variants import Variant

STAT = INVENTORY["marketStatIndices"]["StatSpellPiercing"]
RESISTS = [v for k,v in INVENTORY["marketStatIndices"].items() if k.endswith("Resistance")]
VIOLET = "e30665c35f4011fdd2503b5a8cad1f40db61ac6c98fda7672ae2128fe32253ab"


def validate_target(encounter):
    targets = encounter.get("targets")
    if not isinstance(targets,list) or len(targets)!=1 or not isinstance(targets[0],dict):
        raise ValueError("Unverified piercing target")
    values = targets[0].get("stats")
    if (not isinstance(values,list) or len(values)<=max(RESISTS) or
            any(type(values[k]) not in (int,float) or values[k]!=0 for k in RESISTS)):
        raise ValueError("Unverified target resistance")


def total(catalog, gear):
    points = 0
    for ident in gear.values():
        if ident:
            value = catalog.raw_stats(Variant(ident)).get(STAT,0)
            if type(value) is not int or value<0:
                raise ValueError("Invalid spell piercing")
            points += value
    return points


def projected(catalog, spec, gear, slot):
    from native_loot import passive_row
    ident = gear[slot]
    points = total(catalog,gear)
    if not 1<=points<=8 or (points>=6 and spec!="mage-fire"):
        raise ValueError("Unverified spell piercing loadout")
    item = deepcopy(catalog.items[ident])
    if item.get("areaTypes"):
        # 2134 uses area effects only at four and five pieces. passive_row
        # still requires exactly one member in the resulting equipment.
        if ident!=273051 or slot!="shoulders" or digest(item)!=VIOLET:
            raise ValueError("Unverified area effect")
        del item["areaTypes"]
    stats = item["scalingOptions"]["0"]["stats"]
    if stats.pop(str(STAT),0)<=0:
        raise ValueError("Missing piercing stat")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    if spec=="paladin-retribution":
        # The dedicated engine has no active piercing roll. A zero-effect
        # conversion also requires identical Go fights for this exact piece.
        if points>5 or slot in ("main_hand","off_hand","relic"):
            raise ValueError("Unverified paladin piercing")
        row = passive_row(plain,ident,"paladin",gear.values(),spec=spec,slot=slot)
    elif slot=="ranged":
        row = stat_row(plain,ident)
    elif slot in ("main_hand","off_hand"):
        row = translate(plain,ident,"spec",ident)
    else:
        row = passive_row(plain,ident,"spec",gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"]:
        raise ValueError("Unverified slot")
    return row if spec=="paladin-retribution" else row | {"gildraSpellPiercing":points}


TABLE = Path(__file__).with_name("native-piercing.json")
SHA256 = "a82be938d43af9efdc1972f0b9b3147a7bc786b65dd4e98a838fc8e3e86784f9"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Invalid piercing measurements")
    data = json.loads(raw)
    if any(data[k]!=v for k,v in REVISIONS.items()):
        raise ValueError("Mismatched piercing revisions")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


def checked_row(catalog,spec,gear,slot,trial):
    ident = gear[slot]
    record = measurements().get((spec,ident,slot))
    if (type(ident) is not int or not record or
            record[:2]!=[digest(catalog.items[ident]),digest(trial)]):
        raise ValueError("Unverified piercing placement")
    row = projected(catalog,spec,gear,slot)
    if digest(row)!=record[2]:
        raise ValueError("Different piercing projection")
    return row,record[3]
