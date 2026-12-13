"""Stationary raid-target DPS controls for exact utility effects and preset gear."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_hands import translate
from native_regen import REVISIONS

ENCOUNTER = "3e1c39e34ca8ec4364757f050732fecd6b6576cdead5643a1b585c8715fb9105"
# Only these reviewed modifiers to movement, recovery, lockpicking,
# pickpocket/distract and threat. A shared aura name does not qualify.
ADDITIONAL = {
    5192:1291987, 6321:1292121, 6323:1292142, 6693:1293199,
    13505:17625, 18463:1302345, 273824:1292581, 273842:1292683,
}
SPELLS = {
    **ADDITIONAL,
    1155:1292652, 2280:1292546, 3748:1292150, 6319:1292149, 9452:11789,
    10776:1293819, 10837:1300001, 11726:1292574, 12556:1300925, 13385:1293068,
    17739:1294786, 18313:1292149, 18345:19786, 18425:1302346, 18722:7219,
    22257:1300755, 273457:1292222, 273645:1292268, 274042:1293068,
}


def project(catalog, ident, engine, spec, slot, gear):
    from native_loot import engine_id, passive_row
    item = deepcopy(catalog.items[ident])
    effects = item.pop("itemEffects", [])
    if (type(ident) is not int or ident not in SPELLS or len(effects)!=1
            or effects[0]["buffId"]!=SPELLS[ident] or item.get("procRate")
            or set(effects[0])-{"buffId","buffName","effectDurationMs"}
            or effects[0].get("effectDurationMs",-1)!=-1):
        raise ValueError("Unreviewed utility effect")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    if slot in ("main_hand","off_hand"):
        row = translate(plain,ident,engine,engine_id(engine,ident))
    else:
        row = passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"] or gear[slot]!=ident:
        raise ValueError("Wrong utility placement")
    return row


TABLE = Path(__file__).with_name("native-utility.json")
SHA256 = "3456d373cea07caf31b59ffaf006a03c908c355ca0107b2de174d5281ec93a7a"


def decode(raw):
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Unexpected utility measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in (REVISIONS | {"encounter":ENCOUNTER}).items()):
        raise ValueError("Different utility revisions")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


@lru_cache(maxsize=1)
def measurements():
    return decode(TABLE.read_bytes())


def checked_row(catalog, spec, engine, gear, slot, trial, encounter):
    if digest(encounter)!=ENCOUNTER:
        raise ValueError("Unverified utility encounter")
    ident = gear[slot]
    record = measurements().get((spec,ident,slot))
    if (type(ident) is not int or not record or record[:2]!=[digest(catalog.items[ident]),digest(trial)]
            or engine!=("paladin" if spec=="paladin-retribution" else "spec")):
        raise ValueError("Unverified utility placement")
    row = project(catalog,ident,engine,spec,slot,gear)
    if digest(row)!=record[2]:
        raise ValueError("Different utility conversion")
    return row,record[3]
