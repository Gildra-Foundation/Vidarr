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

from native_armor import ARMOR, BONUS
from native_hands import translate


ITEMS = (7717,9418,9477,10758,10805,10847,11816,12463,12592,13183,13361,13393,17943,18324,276419)


def project(catalog, ident, spec):
    item = deepcopy(catalog.items[ident])
    for key in ("itemEffects","procRate","creatureFamilies","mobTypes","setId","setName"):
        item.pop(key,None)
    scaling = item["scalingOptions"]["0"]
    if "mobTypeStats" in scaling:
        if ident!=10805 or scaling.pop("mobTypeStats")!=[{"mobTypes":[8],"stats":{"14":15,"15":15}}]:
            raise ValueError("Unexpected creature stats")
    stats = scaling.get("stats",{})
    if str(BONUS) in stats:
        if ident!=17943 or stats.pop(str(BONUS))!=40:
            raise ValueError("Unexpected bonus armor")
        if spec!="priest-shadow":
            stats[str(ARMOR)] = 40
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    return translate(plain,ident,"spec",ident)


ADDITIONAL = (9467,11684,13408,14576)
EXTRA_TABLE = Path(__file__).with_name("native-hybrid.json")
EXTRA_HASH = "642b0c6e9b0721645ca32fe286a1cc21b890c12d26e935786978dd6248b2165f"
TABLE = Path(__file__).with_name("native-conditional-events.json")
SHA256 = "b3fff28fc81aa44d8a90c11220a8d50ed1b479618476ad57f2e768e1099b3859"


@lru_cache(maxsize=2)
def measurements(additional=False):
    path,expected = (EXTRA_TABLE,EXTRA_HASH) if additional else (TABLE,SHA256)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError("Changed main-hand measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different simulation inputs")
    return {(spec,i):record for spec,i,*record in data["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    record = measurements(ident in ADDITIONAL).get((spec,ident))
    if (engine!="spec" or slot!="main_hand" or type(ident) is not int or not record
            or digest(encounter)!=ENCOUNTER or record[0]!=digest(catalog.items[ident]) or record[2]!=digest(trial)):
        raise ValueError("Unverified main-hand rotation")
    row = project(catalog,ident,spec)
    if digest(row)!=record[1]:
        raise ValueError("Changed main-hand translation")
    return row,record[3]
