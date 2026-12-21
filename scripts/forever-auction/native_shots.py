"""Translate pinned ranged or melee procs only for rotations without the corresponding attacks."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

from native_ranged import stat_row
from native_conditional_events import project as main_hand
from native_hands import translate


SABER = 274603
RANGED = (3078,9412,18388,274425)


ITEMS = (*RANGED,SABER)


def project(catalog,i):
    item = deepcopy(catalog.items[i])
    del item["itemEffects"],item["procRate"]
    if i==18388:
        # No shots on the measured rotation, so ranged hit cannot contribute.
        if item.pop("creatureFamilies")!=[4] or item.pop("pseudoStats")!=[0]*24+[1]+[0]*15:
            raise ValueError("Unexpected creature or ranged hit")
    plain = copy(catalog)
    plain.items = catalog.items | {i:item}
    return stat_row(plain,i) if i==274425 else translate(plain,i,"spec",i)


TABLE = Path(__file__).with_name("native-shots.json")
SHA256 = "63b85f42f215c8b02cdca88e7b00f58fe8f9cecadcce61062318a40af2d970b9"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed ranged or melee measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different simulation inputs")
    return {(spec,i):record for spec,i,*record in data["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    record = measurements().get((spec,ident))
    if (engine!="spec" or type(ident) is not int or not record or slot!=record[0]
            or digest(encounter)!=ENCOUNTER or record[1]!=digest(catalog.items[ident]) or record[3]!=digest(trial)):
        raise ValueError("Unverified ranged or melee rotation")
    row = main_hand(catalog,ident,spec) if ident==SABER else project(catalog,ident)
    if digest(row)!=record[2]:
        raise ValueError("Changed ranged or melee translation")
    return row,record[4]
