"""Stoneflower DPS controls. The preset never loses health, so no HP5 is simulated."""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_armor import ARMOR, BONUS
from native_hands import translate
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog

ITEM = 18353
DELTAS = {"druid-balance":506,"hunter-marksmanship":0,"priest-shadow":0,"shaman-elemental":110}
TABLE = Path(__file__).with_name("native-stoneflower.json")
SHA256 = "efafbed0d0a4daea2e17e5130e3d79ae676f55ff85cfc4578df34eed594b7e3b"


def project(catalog,spec,gear):
    from native_loot import engine_id
    if spec not in DELTAS or gear.get("main_hand")!=ITEM or gear.get("off_hand"):
        raise ValueError("Unexpected Stoneflower placement")
    item = deepcopy(catalog.items[ITEM])
    scaling = item["scalingOptions"]["0"]
    stats = scaling["stats"]
    if scaling.pop("hp5",None)!=18 or stats.pop(str(BONUS),None)!=110 or str(ARMOR) in stats:
        raise ValueError("Different Stoneflower properties")
    if DELTAS[spec]:
        stats[str(ARMOR)] = 110
    return translate(MarketCatalog([item],[]),ITEM,"spec",engine_id("spec",ITEM))


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA256:
        raise ValueError("Changed Stoneflower measurements")
    table = json.loads(raw)
    if any(table.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different Stoneflower revision")
    return {r["spec"]:r for r in table["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    record = measurements().get(spec)
    if (engine!="spec" or slot!="main_hand" or digest(encounter)!=ENCOUNTER or not record
            or record["item"]!=digest(catalog.items[ITEM]) or record["trial"]!=digest(trial)):
        raise ValueError("Unverified Stoneflower profile")
    row = project(catalog,spec,gear)
    if digest(row)!=record["row"]:
        raise ValueError("Changed Stoneflower conversion")
    return row,record["direct"]
