"""Measured off-hand swaps for the ranged hunter preset in Dire Maul."""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_hands import translate
from native_justice import PATCH
from native_regen import REVISIONS
import native_utility
from variants import MarketCatalog

SPEC = "hunter-marksmanship"
CASES = ((18392,None),(18463,None),(18310,3),(18310,4))
TABLE = Path(__file__).with_name("native-dire-offhand.json")
SHA256 = "2259a71f1f3c9968fdbba3df4b97bd94f65f0f2a6f4478ef97d1d6c4dd10c025"


def project(catalog,ident,target,gear):
    if type(ident) is not int or (ident,target) not in CASES or gear.get("off_hand")!=ident or gear.get("main_hand")!=18838:
        raise ValueError("Unverified hunter loadout")
    if ident==18463:
        return native_utility.project(catalog,ident,"spec",SPEC,"off_hand",gear)
    item = deepcopy(catalog.items[ident])
    scaling = item["scalingOptions"]["0"]
    stats = scaling["stats"]
    if ident==18392:
        if stats.pop("21",None)!=5 or scaling.pop("weaponSkills",None)!=[dict(skill=9,value=1)]:
            raise ValueError("Changed dagger modifiers")
    else:
        if (item.pop("mobTypes",None)!=[4] or scaling.pop("mobTypeStats",None)!=
                [dict(mobTypes=[4],stats={"14":18,"15":18})]):
            raise ValueError("Changed elemental bonus")
        if target==4:
            for field in ("14","15"):
                stats[field] += 18
    return translate(MarketCatalog([item],[]),ident,"spec",ident)


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed hunter controls")
    table = json.loads(raw)
    if any(table.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH).items()):
        raise ValueError("Wrong hunter revisions")
    return {(r["id"],r["target"]):r for r in table["rows"]}


def checked_row(catalog,ident,target,gear,control,trial,encounter):
    record = measurements().get((ident,target))
    if (not record or record["encounter"]!=digest(encounter) or record["item"]!=digest(catalog.items[ident])
            or record["control"]!=digest(control) or record["trial"]!=digest(trial)):
        raise ValueError("Different hunter control")
    row = project(catalog,ident,target,gear)
    if digest(row)!=record["row"]:
        raise ValueError("Changed hunter translation")
    return row,(record["before"],record["after"])
