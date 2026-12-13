"""Stationary DPS only, with one Violet piece or the Horde-only Uldaman helmet."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_hand_controls import ORC, horde_profile
from native_justice import PATCH
from native_regen import REVISIONS
from native_sets import isolated
from native_utility import ENCOUNTER
from variants import Variant

ROBE, HELM = 273044, 9394
SPELLS = {ROBE:[12685],HELM:[22641]}
HASHES = {
    ROBE:"0ec143ca5c0c54f21ffe824b5cd895e101cea9367e0092fdd1763e66a8f2bc49",
    HELM:"b40d16b5ce216404d17799197691da4f979d90b8c60edec6fc6c7044bc210068",
}
TABLE = Path(__file__).with_name("native-violet.json")
SHA = "2f079718091bc31b4e710b763ff2709104ec6ca070d8a483728ca7c91c309b7f"


def bind(spec,engine,profile,original,player,book,change):
    i = change["item"]["id"]
    if i==HELM:
        spec,profile,original,_ = horde_profile(spec,engine,profile,player,book,change,6907)
    else:
        sources = book.drops.get(Variant(i),())
        if change.get("acquisition","loot")!="loot" or [(s["location"],s["npcId"]) for s in sources]!=[
                ("city-of-dalaran",246016)]:
            raise ValueError("Unverified Violet source")
    return spec,profile,original


def project(catalog,i,engine,spec,slot,gear):
    from native_loot import passive_row
    if (type(i) is not int or i not in SPELLS or gear.get(slot)!=i or (spec==ORC)!=(i==HELM)
            or slot!=("head" if i==HELM else "chest")):
        raise ValueError("Unverified Violet or helmet placement")
    item = deepcopy(catalog.items[i])
    if digest(item)!=HASHES[i] or [e["buffId"] for e in item.pop("itemEffects")]!=SPELLS[i]:
        raise ValueError("Changed Violet or helmet effect")
    isolated(catalog,i,gear.values())
    item.pop("procRate",None)
    # The robe is the only piece of set 2134. The first bonus requires two.
    if i==ROBE and item.pop("areaTypes")!=[10]:
        raise ValueError("Different Violet area")
    plain = copy(catalog)
    plain.items = catalog.items | {i:item}
    return passive_row(plain,i,engine,gear.values(),spec=spec,slot=slot)


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA:
        raise ValueError("Changed Violet measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Changed Violet inputs")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    i = gear[slot]
    record = measurements().get((spec,i,slot))
    if (not record or engine!=("paladin" if spec=="paladin-retribution" else "spec")
            or digest(encounter)!=ENCOUNTER or record[1]!=digest(trial)):
        raise ValueError("Unverified Violet or helmet trial")
    row = project(catalog,i,engine,spec,slot,gear)
    if digest(row)!=record[0]:
        raise ValueError("Changed Violet projection")
    return row,record[2]
