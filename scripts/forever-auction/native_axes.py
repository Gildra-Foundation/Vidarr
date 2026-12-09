"""One-handed rogue axes, plus specific conditional hand trials without incoming damage."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_conditional_events import project
from native_hands import translate
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

AXE = "0763b9073c28328138b9f4814e0f0f071c50e08c3021efe4fef59d9551b07117"
SHA = "720bd9fa3730b153136eed50e0b8cd5c6a9efc13dd61890704e10e1510295918"
PLAIN = (1292,5196,6692,18347,270256)
OTHER = {11702:1300763,273046:1293345,274430:1294065,274290:1293700}


def applies(spec,i):
    return i in OTHER or (spec=="rogue-combat" and i in PLAIN)


@lru_cache(maxsize=1)
def measurements():
    raw = Path(__file__).with_name("native-axes.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA:
        raise ValueError("Changed axe measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER,axe=AXE).items()):
        raise ValueError("Changed build inputs")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


def validate(bundle,spec):
    if spec=="rogue-combat":
        marker = bundle/"AXE-REVISION"
        if not marker.is_file() or marker.read_text().strip()!=AXE:
            raise ValueError("Missing rogue axe correction")


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    i = gear[slot]
    record = measurements().get((spec,i,slot))
    if (type(i) is not int or not record or engine!="spec" or digest(encounter)!=ENCOUNTER
            or record[0]!=digest(catalog.items[i]) or record[2]!=digest(trial)):
        raise ValueError("Unverified axe or shield profile")
    row = translate(catalog,i,engine,i) if i in PLAIN else project(catalog,i,spec)
    if record[1]!=digest(row):
        raise ValueError("Different axe or shield translation")
    return row,record[3]
