"""Forever relics in the measured DPS presets. Do not copy Classic effects."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from native_utility import ENCOUNTER
from calibrate import digest

TOTEM = 22395
ITEMS = {
    22397: ("druid-balance","Idol","780d1dc33bc1a7ab6a8b13300c69a68cef7815c1b67dbff0a0383a6a40cd5b97"),
    23198: ("druid-balance","Idol","431be282cc4988e98d7888658b6a6218c5f1daef306eaee30580ba575968c679"),
    22400: ("paladin-retribution","Libram","d945af11879da1b9e9cfe7ba0b0e9fb932c4896a8402523a5d901b80bb7382a6"),
    23201: ("paladin-retribution","Libram","4b80744ce4be5027c99c3b565c97599121c4b61c58a09d3b16cf048c18edfd8e"),
    TOTEM: ("shaman-elemental","Totem","b5f3e583768d8d5248f2f4877425b29c80c9c660cfc59136dc06e42a0b2d5f6a"),
}


def project(catalog,ident,spec,engine):
    from native_loot import engine_id
    if type(ident) is not int or ident not in ITEMS:
        raise ValueError("Unknown relic")
    expected,kind,sha = ITEMS[ident]
    item = catalog.items[ident]
    if spec!=expected or engine!=("paladin" if kind=="Libram" else "spec") or digest(item)!=sha:
        raise ValueError("Changed relic or specialization")
    row = dict(id=engine_id(engine,ident),name=item["name"],slot="Relic",subclass=kind,
               equipSlots=["relic"],effects=[],stats={})
    if ident==TOTEM:
        row["foreverShock"] = 27859
    return row


@lru_cache(maxsize=1)
def measurements():
    raw = Path(__file__).with_name("native-relics.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!="1dfa8fdba60a57b9fcda7e84199abe03476d07dee9d39d9bca950fbafb16c3fa":
        raise ValueError("Changed relic measurements")
    return {int(i):tuple(r) for i,r in json.loads(raw).items()}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    row = project(catalog,ident,spec,engine)
    request,expected,full,_ = measurements()[ident]
    if (slot!="relic" or gear.get("ranged") or digest(encounter)!=ENCOUNTER
            or digest(trial)!=request or digest(row)!=expected):
        raise ValueError("Different relic profile")
    return row,full


def validate(bundle,player,original,slot):
    marker = bundle/"RELIC-REVISION"
    if (slot!=16 or player.original[slot].base or original.get("ranged") or player.request["raid"].get("tanks")
            or not marker.is_file() or marker.read_text().strip()!=
            "38d7768a3109e77b32323191bf62f9af207b68a117af32df3b94a05c84f439a7"):
        raise ValueError("Unverified relic baseline")
