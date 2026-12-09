"""Swine Fists have no triggered damage on the pinned non-Swine raid target."""
from copy import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

ITEM = 10760
TABLE = Path(__file__).with_name("native-swine.json")
SHA256 = "1bbebca8e4abceccc5a181dd527e19f1ba0a2c86beac2da8a05a78342be36427"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed glove measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Changed glove inputs")
    return data["rows"]


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    from native_loot import passive_row
    record = measurements().get(spec)
    if (slot!="hands" or gear.get(slot)!=ITEM or not record
            or engine!=("paladin" if spec=="paladin-retribution" else "spec")
            or digest(encounter)!=ENCOUNTER or record["trial"]!=digest(trial)
            or record["item"]!=digest(catalog.items[ITEM])):
        raise ValueError("Unverified glove comparison")
    item = dict(catalog.items[ITEM])
    del item["creatureFamilies"],item["itemEffects"]
    plain = copy(catalog)
    plain.items = catalog.items | {ITEM:item}
    row = passive_row(plain,ITEM,engine,gear.values(),spec=spec,slot=slot)
    if digest(row)!=record["row"]:
        raise ValueError("Changed glove stats")
    return row,record["after"]
