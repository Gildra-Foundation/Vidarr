"""Trueaim on two measured rotations without melee swings."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

ITEM = 13255
HUNTER = "hunter-marksmanship"
SHAMAN = "shaman-elemental"
TABLE = Path(__file__).with_name("native-trueaim.json")
SHA256 = "49b56d6e51f21e6c7ac08797bf940908fe0546be362c49cbe74adeb95df772e6"


def project(catalog,spec,gear):
    from native_loot import passive_row
    if spec not in (HUNTER,SHAMAN) or gear.get("hands")!=ITEM:
        raise ValueError("Unverified Trueaim placement")
    item = deepcopy(catalog.items[ITEM])
    stats = item["scalingOptions"]["0"]["stats"]
    if item.pop("pseudoStats",None)!=[3 if i==24 else 0 for i in range(40)] or stats.pop("37",None)!=1:
        raise ValueError("Changed Trueaim properties")
    plain = copy(catalog)
    plain.items = catalog.items | {ITEM:item}
    row = passive_row(plain,ITEM,"spec",gear.values(),spec=spec,slot="hands")
    # Only the hunter uses ranged physical attacks. The measured shaman
    # rotation performs neither ranged nor melee rolls.
    row["stats"]["rangedHit"] = 3
    if spec==HUNTER:
        row["stats"]["rangedDamage"] = 1
    return row


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed Trueaim measurements")
    table = json.loads(raw)
    if any(table.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different Trueaim revision")
    return {r["spec"]:r for r in table["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    record = measurements().get(spec)
    if (engine!="spec" or slot!="hands" or type(gear.get(slot)) is not int or digest(encounter)!=ENCOUNTER
            or not record or record["item"]!=digest(catalog.items[ITEM]) or record["trial"]!=digest(trial)):
        raise ValueError("Unverified Trueaim profile")
    row = project(catalog,spec,gear)
    if digest(row)!=record["row"]:
        raise ValueError("Changed Trueaim translation")
    return row,record["after"]
