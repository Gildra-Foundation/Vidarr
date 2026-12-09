"""Model only the ordinary armor of isolated Ironweave pieces on exact caster profiles."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_armor import BONUS
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

ITEMS = {22302:("head",130),22303:("legs",70),22311:("feet",90),22313:("wrist",70)}
TABLE = Path(__file__).with_name("native-ironweave.json")
SHA256 = "3f29ab126a2247f003f696cd70bdea1242631bf1e91f2786c521a902e2659255"


def project(catalog,ident,spec,slot,gear):
    from native_loot import passive_row
    if type(ident) is not int or ident not in ITEMS or gear.get(slot)!=ident:
        raise ValueError("Unexpected Ironweave placement")
    item = deepcopy(catalog.items[ident])
    amount = item["scalingOptions"]["0"]["stats"].pop(str(BONUS),None)
    if type(amount) is not int or ITEMS[ident]!=(slot,amount) or item.get("setId")!=520:
        raise ValueError("Different Ironweave armor")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    return passive_row(plain,ident,"spec",gear.values(),spec=spec,slot=slot)


def decode(raw):
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed Ironweave measurements")
    table = json.loads(raw)
    if any(table.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different Ironweave revision")
    return {(r["spec"],r["id"],r["slot"]):r for r in table["rows"]}


@lru_cache(maxsize=1)
def measurements():
    return decode(TABLE.read_bytes())


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    record = measurements().get((spec,ident,slot))
    if (engine!="spec" or digest(encounter)!=ENCOUNTER or not record
            or record["item"]!=digest(catalog.items[ident]) or record["trial"]!=digest(trial)):
        raise ValueError("Unverified Ironweave profile")
    row = project(catalog,ident,spec,slot,gear)
    if digest(row)!=record["row"]:
        raise ValueError("Changed Ironweave conversion")
    return row,record["direct"]
