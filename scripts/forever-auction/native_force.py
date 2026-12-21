"""One measured warrior glove placement. The original set must not be broken."""
from copy import copy, deepcopy

from calibrate import digest
from native_armor import ARMOR, BONUS
from native_utility import ENCOUNTER

ITEM = 18383
SPELL = "Equip: Force Imbued (1302248)"
PATCH = "77bea2522a0c2cd619e897c16c89dc09783efa1c43f2ef3d2d3f351fe0f2d5c6"
ITEM_HASH = "6ed24f78434b34077e5200d0da495c06f9d7692842bfd92ab188f942744f5f72"
TRIAL = "418e668d3a7715ffedf4a05d1d11ecb83c738d166743c60d8fc8c0a64d6e0a80"
RESULT = "46cd1c80c742e697c26d2a73a2ace9c65130c79dd41a84ea9b3bbaa7edeafdf6"


def validate(bundle,original):
    marker = bundle/"FORCE-REVISION"
    if original.get("hands")!=0 or not marker.is_file() or marker.read_text().strip()!=PATCH:
        raise ValueError("Unverified Force Imbued baseline")


def project(catalog,gear):
    from native_loot import passive_row
    ident = gear.get("hands")
    if type(ident) is not int or ident!=ITEM or digest(catalog.items[ITEM])!=ITEM_HASH:
        raise ValueError("Unexpected Force Imbued item")
    item = deepcopy(catalog.items[ITEM])
    del item["itemEffects"]
    stats = item["scalingOptions"]["0"]["stats"]
    stats[str(ARMOR)] += stats.pop(str(BONUS))
    plain = copy(catalog)
    plain.items = catalog.items | {ITEM:item}
    row = passive_row(plain,ITEM,"spec",gear.values(),spec="warrior-fury",slot="hands")
    row["effects"] = [SPELL]
    if digest(row)!="1dabc5291a36c04ea782096a87aee0db25269247ee73a4aed377721c53cf0b08":
        raise ValueError("Different glove projection")
    return row


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    if (spec!="warrior-fury" or engine!="spec" or slot!="hands"
            or digest(encounter)!=ENCOUNTER or digest(trial)!=TRIAL):
        raise ValueError("Unverified Force Imbued trial")
    return project(catalog,gear),RESULT
