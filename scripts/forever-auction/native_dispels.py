"""Stationary DPS only. The target neither attacks nor applies poison or roots."""
from copy import copy, deepcopy

from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

EFFECTS = {17744:[1294777,21954],273089:[1291758],273293:[1292039],273839:[1292670]}
HASHES = {
    17744:"18321b266721827257f4e2f89801001ef7946b15bcedf56dcaa684b4d1e5f19b",
    273089:"91764acad3e34e5059168e89e432ff77b0514e9d3f01be0bb870705b45b04358",
    273293:"d278dbf1149733e174d3ffa058b6cfad39dbbebd53de1269b90af947de73cf65",
    273839:"298fe67400c9f81a717a2b9d0fb33e6c537cdad5ace55de17627d18969e53500",
}


def project(catalog,ident,engine,spec,slot,gear):
    from native_loot import passive_row
    if type(ident) is not int or ident not in HASHES or gear.get(slot)!=ident:
        raise ValueError("Unreviewed gear")
    item = deepcopy(catalog.items[ident])
    if digest(item)!=HASHES[ident] or [e["buffId"] for e in item.pop("itemEffects")]!=EFFECTS[ident]:
        raise ValueError("Changed conditional effect")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    row = passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"]:
        raise ValueError("Different slot")
    return row


TABLE = Path(__file__).with_name("native-dispels.json")
SHA256 = "8a1a58b064cea17e6e8255edd4ff7694434ee8af2d6ae5ccbb82a54e8e641f3e"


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
