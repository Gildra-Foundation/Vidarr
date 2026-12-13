"""Flame Lash for the measured rogue on the fixed non-orc training target."""
from copy import copy, deepcopy

from calibrate import digest
from native_utility import ENCOUNTER

ITEM = 22321
SPELL = "Equip: Flame Lash (27656)"
PATCH = "9cfc78011fb90565bfa66c691273fcc45bbc2f15e28403ba0eca733ae22e49fb"
ITEM_HASH = "511a4a2245fa9aad05366d6fc587669646dd74ee65601c1e9eb53fd8789f8f03"
TRIAL = "7ca97fc0d08e8d9cdfd15a70961d5856b521106fe7ad2a92b978b02bedb64d0c"
RESULT = "6b04b349c1c4fee8661aebd867522ca51460c3036a9c078ea4ef6aae6fc4de26"


def validate(bundle):
    marker = bundle/"LASH-REVISION"
    if not marker.is_file() or marker.read_text().strip()!=PATCH:
        raise ValueError("Unverified Flame Lash build")


def project(catalog,gear,slot):
    from native_loot import passive_row
    ident = gear.get(slot)
    if type(ident) is not int or ident!=ITEM or list(gear.values()).count(ITEM)!=1:
        raise ValueError("Invalid unique trinket")
    item = deepcopy(catalog.items[ITEM])
    if (digest(item)!=ITEM_HASH or item.pop("creatureFamilies")!=[10] or
            item.pop("procRate")!={"kind":1,"rate":1.95,"status":1}):
        raise ValueError("Unexpected Flame Lash item")
    del item["itemEffects"]
    plain = copy(catalog)
    plain.items = catalog.items | {ITEM:item}
    row = passive_row(plain,ITEM,"spec",gear.values(),spec="rogue-combat",slot=slot)
    row["effects"] = [SPELL]
    if digest(row)!="bffb7cc15cf62edde2cd5ca9295d4c40e24b69a385e87c70ce5ec4b6f64dd451":
        raise ValueError("Different Flame Lash projection")
    return row


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    if (spec!="rogue-combat" or engine!="spec" or slot!="trinket2"
            or digest(encounter)!=ENCOUNTER):
        raise ValueError("Unverified Flame Lash scope")
    if digest(trial)!=TRIAL:
        raise ValueError("Unverified Flame Lash trial")
    return project(catalog,gear,slot),RESULT
