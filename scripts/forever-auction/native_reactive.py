"""Stat comparisons for three effects triggered only by incoming melee hits or blocks."""
from copy import copy, deepcopy

from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

# Full item hashes include event, trigger, cooldown, conditional stats and proc rate.
ITEMS = {
    18326: "1c38041edbf8d57360085d8f9cf9027b01d27055a2367b33e084edb069cb5f91",
    276742: "02405318aa4b6598f8ea6bca60ad07cbb78e28e316ed57ffa0603f0ee75f725d",
    274651: "a81ca6e33b9bee4f1e711be1cec1208c493c1d0d49392d56377f28014ae91757",
}
EFFECTS = {18326:(1302193,),276742:(1308777,),274651:(1294666,)}


def project(catalog, ident, engine, spec, slot, gear):
    from native_loot import passive_row
    if (type(ident) is not int or ident not in ITEMS or gear.get(slot)!=ident
            or digest(catalog.items[ident])!=ITEMS[ident]):
        raise ValueError("Unreviewed incoming hit effect")
    item = deepcopy(catalog.items[ident])
    del item["itemEffects"]
    item.pop("procRate",None)
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    row = passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"]:
        raise ValueError("Wrong incoming hit slot")
    return row


TABLE = Path(__file__).with_name("native-reactive.json")
SHA256 = "0c7082f76aef851efef88ca5d1b14cb5e1854134cd5fd119f8bac152c59affc8"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed incoming-hit measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Changed incoming-hit inputs")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


def validate_request(request):
    if request["raid"].get("tanks",[])!=[] or digest(request["encounter"])!=ENCOUNTER:
        raise ValueError("Unverified incoming melee")


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    record = measurements().get((spec,ident,slot))
    if (type(ident) is not int or not record or engine!=("paladin" if spec=="paladin-retribution" else "spec")
            or digest(encounter)!=ENCOUNTER or record[1]!=digest(trial)):
        raise ValueError("Unverified incoming hit profile")
    row = project(catalog,ident,engine,spec,slot,gear)
    if digest(row)!=record[0]:
        raise ValueError("Changed incoming hit projection")
    return row,record[2]
