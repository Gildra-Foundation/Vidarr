"""Limit shield comparisons to the measured warrior and the actual dungeon faction."""
from copy import copy, deepcopy

from calibrate import digest
from native_hand_controls import horde_profile
from native_hands import translate
from native_utility import ENCOUNTER
from variants import Variant

RECORDS = {
    5443: {
        "spec": "warrior-fury",
        "sources": [["the-deadmines", 3586]],
        "effects": [1291908],
        "item": "dbbda568b99bc1fe29419eb19a2d2c2f106ec00374a8886ce28789601d0c1924",
        "row": "e2603b37a8a2a05742e1eb1f42389e4f450a66b17d968ed53ce3f6c81bcf7f22",
        "trial": "e760cc001545a6b8361331725d9aa71719fa1c8d6fb6a1145fe8084b53e6b41e",
        "after": "d522cb03450556bafb1aeb1e36d68dfe02f1aa12308a0d6b2c0cf950ed072971",
    },
    9404: {
        "spec": "warrior-fury-orc-control",
        "sources": [["uldaman", 6908]],
        "effects": [12438],
        "item": "dc64f3e848b30cd50b93a77ff73c2e6ac5342d55471c44d93a6906e40d923645",
        "row": "3c5f20f229adce120b2cf093ba52cfefe971f90e43aa1a2b2268dfec7297cb44",
        "trial": "8007c09c0773d71bff3c83a6ae275aa63ec443ae8fd2a35933d1f3d30aa5b5cd",
        "after": "34e746e6225a1842f19132f6c8ffc8f300ee141484b9880610363daafcb4a408",
    },
}


def bind(spec,engine,profile,original,player,book,change):
    i = change["item"]["id"]
    sources = book.drops.get(Variant(i),())
    if (spec!="warrior-fury" or engine!="spec" or change["slot"]!="OffHand"
            or change.get("acquisition","loot")!="loot"
            or [[r["location"],r["npcId"]] for r in sources]!=RECORDS[i]["sources"]):
        raise ValueError("Unverified shield source")
    if i==9404:
        spec,profile,original,_ = horde_profile(spec,engine,profile,player,book,change,6908)
    return spec,profile,original


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    i = gear[slot]
    record = RECORDS.get(i)
    if (not record or type(i) is not int or engine!="spec" or spec!=record["spec"] or slot!="off_hand"
            or digest(encounter)!=ENCOUNTER or digest(trial)!=record["trial"]):
        raise ValueError("Unverified shield trial")
    return project(catalog,i,engine,spec,slot,gear),record["after"]


def project(catalog,i,engine,spec,slot,gear):
    from native_loot import engine_id, isolated
    record = RECORDS[i]
    if spec!=record["spec"] or slot!="off_hand" or gear.get(slot)!=i or engine!="spec":
        raise ValueError("Unverified shield placement")
    item = deepcopy(catalog.items[i])
    if digest(item)!=record["item"] or [e["buffId"] for e in item.pop("itemEffects")]!=record["effects"]:
        raise ValueError("Changed shield effect")
    item.pop("procRate",None)
    plain = copy(catalog)
    plain.items = catalog.items | {i:item}
    isolated(plain,i,gear.values())
    row = translate(plain,i,engine,engine_id(engine,i))
    if digest(row)!=record["row"]:
        raise ValueError("Changed shield translation")
    return row
