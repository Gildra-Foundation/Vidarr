"""Use only measured profiles where the omitted proc has no triggering event."""
from copy import copy,deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_hands import translate
from native_justice import PATCH
from native_regen import REVISIONS
from native_sets import isolated
from native_utility import ENCOUNTER

MELEE = frozenset((5197,6220,6472,6681,6904,6909,7682,7710,9446,9453,11121,12243,
                   12992,13953,14024,14145,273819,273841))
RANGED = frozenset((6469,18755,272999,274293))
INCOMING = frozenset((9458,))
ITEMS = MELEE | RANGED | INCOMING
TABLE = Path(__file__).with_name("native-quiet.json")
SHA = "d454f7692feeab4e0dbd65dd1b2aa7132e13d63355c5355357925a1f47582f78"


def project(catalog,i,gear):
    isolated(catalog,i,gear.values())
    item = deepcopy(catalog.items[i])
    del item["itemEffects"]
    item.pop("procRate",None)
    if i==9446 and item.pop("mobTypes")!=[7]:
        raise ValueError("Unexpected mechanical target restriction")
    plain = copy(catalog)
    plain.items = catalog.items | {i:item}
    return translate(plain,i,"spec",i)


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA:
        raise ValueError("Changed attack measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different attack inputs")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    i = gear[slot]
    record = measurements().get((spec,i,slot))
    if (type(i) is not int or i not in ITEMS or engine!="spec" or not record
            or digest(encounter)!=ENCOUNTER or record[2]!=digest(trial)):
        raise ValueError("Unverified attack profile")
    if record[0]!=digest(catalog.items[i]):
        raise ValueError("Changed attack item")
    row = project(catalog,i,gear)
    if record[1]!=digest(row):
        raise ValueError("Changed attack projection")
    return row,record[3]
