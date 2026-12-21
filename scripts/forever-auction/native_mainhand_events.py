"""Translate pinned main-hand procs only for rotations with no melee attacks."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

from native_hands import translate


ITEMS = (9379,9475,9478,9639,10761,10772,10797,10803,10804,11086,11635,11744,11803,
         11809,11817,12582,12583,12590,12969,13348,13983,14531,14541,17730,17752,17766,274484)


def project(catalog,ident,spell,rate):
    item = deepcopy(catalog.items[ident])
    effects = item.pop("itemEffects",[])
    info = item.pop("procRate",None)
    # Lord General's 84 attack power is conditional on the proc, never passive.
    if ident==11817 and len(effects)==1:
        if effects[0].pop("scalingOptions",None)!={"0":{"stats":{"14":84,"15":84}}}:
            raise ValueError("Changed conditional attack power")
    if (type(ident) is not int or len(effects)!=1 or effects[0].get("buffId")!=spell
            or set(effects[0])-{"buffId","buffName","effectDurationMs","proc"}
            or effects[0].get("proc")!={"ppm":rate} or not info or info.get("kind")!=1
            or info.get("status") not in (1,3) or info.get("rate")!=rate or not rate>0):
        raise ValueError("Unverified main hand proc")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    row = translate(plain,ident,"spec",ident)
    if "main_hand" not in row["equipSlots"]:
        raise ValueError("Wrong main hand placement")
    return row


TABLE = Path(__file__).with_name("native-mainhand-events.json")
SHA256 = "ab226126e6d2f1cd5266e33ed805855015a81bb2d0a765a1e8cf0e1c71083f7f"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed main-hand measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different simulation inputs")
    return {(spec,i):record for spec,i,*record in data["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    record = measurements().get((spec,ident))
    if (engine!="spec" or slot!="main_hand" or type(ident) is not int or not record
            or digest(encounter)!=ENCOUNTER or record[2]!=digest(catalog.items[ident]) or record[4]!=digest(trial)):
        raise ValueError("Unverified main-hand rotation")
    row = project(catalog,ident,record[0],record[1])
    if digest(row)!=record[3]:
        raise ValueError("Changed main-hand translation")
    return row,record[5]
