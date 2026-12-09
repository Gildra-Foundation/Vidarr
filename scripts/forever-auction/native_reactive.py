"""Stat comparisons for defensive effects on measured profiles without incoming attacks."""
from copy import copy, deepcopy

from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_armor import ARMOR, BONUS
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

# Full item hashes include event, trigger, cooldown, conditional stats and proc rate.
DEFENSIVE = {
    11669: "67692b4a1a875f254028116de924be190809f0bc3ca72ecdd7029ced3a1c11d1",
    13955: "ddebeb21b05ca61cdc833d9dd1dcc0e40d543e464424d19ead9042fc3b2fa1f5",
    18351: "725c742cc669044d9853e5f901ef0d3df85dd934e3a49c2002e3f9224d1107f1",
    11810: "39bd369014c279c38d11bbd3830636c61c33204ce9f397f042ef008a77546d8a",
}
HIDE = {
    6629: "e1694a1ae70cb8670b45f2dd2023ad0c060f0e6b945942e85d185f078d787091",
    6907: "5283b9cee10c8ac64fe6f1cfa4f6c345b83e7e3a643d6a06ebe2ed625bc1a01b",
}
ITEMS = {
    **HIDE,
    **DEFENSIVE,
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
    if ident in DEFENSIVE or ident in HIDE:
        if ident in (18351,6907) and spec!="warrior-fury":
            raise ValueError("Spell reduction may affect self-damage")
        stats = item["scalingOptions"]["0"]["stats"]
        bonus = stats.pop(str(BONUS),0)
        # On the remaining five profiles, Naglering adds no ordinary armor.
        # Removing only its bonus armor reproduced all 750 damage samples there.
        if bonus and spec in ("druid-balance","paladin-retribution","shaman-elemental","warrior-fury"):
            stats[str(ARMOR)] = stats.get(str(ARMOR),0) + bonus
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    row = passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"]:
        raise ValueError("Wrong incoming hit slot")
    return row


TABLE = Path(__file__).with_name("native-reactive.json")
SHA256 = "0c7082f76aef851efef88ca5d1b14cb5e1854134cd5fd119f8bac152c59affc8"


DEFENSE_TABLE = Path(__file__).with_name("native-defensive.json")
DEFENSE_SHA = "4711b99fa05ad5b6e237602cdc040e74046954a36542231b99ba3ed9ad73c211"


HIDE_TABLE = TABLE.with_name("native-hide.json")
HIDE_SHA = "659781e60954fb0cefa02583c15bd6345b66b7feca072926d32c555a0c90fa59"


@lru_cache(maxsize=3)
def measurements(defensive=False,*,hide=False):
    path,sha = (DEFENSE_TABLE,DEFENSE_SHA) if defensive else (TABLE,SHA256)
    if hide:
        path,sha = HIDE_TABLE,HIDE_SHA
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha:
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
    record = measurements(ident in DEFENSIVE,hide=ident in HIDE).get((spec,ident,slot))
    if (type(ident) is not int or not record or engine!=("paladin" if spec=="paladin-retribution" else "spec")
            or digest(encounter)!=ENCOUNTER or record[1]!=digest(trial)):
        raise ValueError("Unverified incoming hit profile")
    row = project(catalog,ident,engine,spec,slot,gear)
    if digest(row)!=record[0]:
        raise ValueError("Changed incoming hit projection")
    return row,record[2]
