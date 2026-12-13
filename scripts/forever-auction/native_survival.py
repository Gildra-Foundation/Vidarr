"""Stationary DPS controls for armor, dodge and healing. No survival estimate."""
from copy import copy, deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER

RING, TUFT, BONES = 1447, 280060, 280065
EFFECTS = {RING:[18826], TUFT:[1315844], BONES:[1315849]}
ACTIVE = {13143:[17252],13164:[17275],280074:[1309551]}
NIGHTSKULKER = 273820
CONTROL = {NIGHTSKULKER:[1292574,1292575],273643:[1292252],274152:[1293306],274641:[1294617]}
SPELLS = EFFECTS | ACTIVE | CONTROL
HASHES = {
    NIGHTSKULKER:"27e6d329d14daddb9ee938ee90e4f4841a8da1d69765fdfab16e88cf8ef2b0a2",
    273643:"3df64cf62302f09a0d522b175472e7b82bb75ca2b8ddabbaa6e1b83d4677622f",
    274152:"bf062b748a32c028a1a44c84180c373cbe545f20ee97dc765a719ad1b0267964",
    274641:"5d554458d7e6a3362deff91069cfbbc8b52471f76c1c55f6880eb2895ab95524",
    13143:"956aaf37ddbd36b77e8e5b5c1deef450fa6b6e43590858ee3c130559391c2e9c",
    13164:"e165a7ea8d9ac979fe4e184cdd3df764d05c3e88fd77f4cb4fe4f0f507af1de8",
    280074:"24d3aedfe95bc464f45fe28d1abe9e0bb9acbf7ca38e7337642eb41e85141c87",
    RING:"39307158e1cea05c750a38a4253d8f90e400d633cac0e001c5d01478ea4eda25",
    TUFT:"b8cb589649e8fb4b454d33854cfaa0b8f03ead916f69585e85b2cfb1088eda08",
    BONES:"217a09f30ceff20317452bc6e8d1d87361b83ee81b16eb42f1ceb93fdd1bd8cf",
}
TABLE = Path(__file__).with_name("native-survival.json")
SHA256 = "535091e7bfd27eae422b174017be86850ea6f1b3eac888851b17df17d9d742a8"


def project(catalog,ident,engine,spec,slot,gear):
    if ident in ACTIVE and spec!="rogue-combat":
        raise ValueError("Unverified active profile")
    return convert(catalog,ident,engine,spec,slot,gear)


def convert(catalog,ident,engine,spec,slot,gear):
    from native_loot import engine_id, isolated, passive_row
    allowed = ("finger1","finger2") if ident in (RING,13143,NIGHTSKULKER) else ("trinket1","trinket2")
    if type(ident) is not int or ident not in HASHES or slot not in allowed or gear.get(slot)!=ident:
        raise ValueError("Unverified defensive slot")
    item = deepcopy(catalog.items[ident])
    if digest(item)!=HASHES[ident] or [e["buffId"] for e in item.pop("itemEffects")]!=SPELLS[ident]:
        raise ValueError("Changed defensive effect")
    if ident==RING and item["scalingOptions"]["0"].pop("hp5",None)!=12:
        raise ValueError("Different health regeneration")
    if ident in (13143,13164,NIGHTSKULKER):
        # These exact records have no permanent stats. Preserve the occupied slot and ID.
        if set(item["scalingOptions"]["0"])!={"randPropPoints","ilvl"}:
            raise ValueError("Unexpected permanent stats")
        isolated(catalog,ident,gear.values())
        return dict(id=engine_id(engine,ident),name=item["name"],equipSlots=list(allowed),stats={},effects=[],
                    slot="Finger" if ident in (13143,NIGHTSKULKER) else "Trinket")
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    row = passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)
    if slot not in row["equipSlots"]:
        raise ValueError("Wrong defensive slot")
    return row


ACTIVE_TABLE = TABLE.with_name("native-active-defenses.json")
ACTIVE_SHA = "c622a3a8704f215ed1c2095df73a246e6266a3bd8cf7398eb91f2c01dbb44a00"


CONTROL_TABLE = TABLE.with_name("native-crowd-control.json")
CONTROL_SHA = "3c33c5a8c3f683f17a710417d5eaec9a363bdd7a74d0a8061780fb616adbeeee"


@lru_cache(maxsize=3)
def measurements(active=False,*,control=False):
    path,sha = (ACTIVE_TABLE,ACTIVE_SHA) if active else (TABLE,SHA256)
    if control:
        path,sha = CONTROL_TABLE,CONTROL_SHA
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha:
        raise ValueError("Changed defensive measurements")
    data = json.loads(raw)
    if any(data.get(k)!=v for k,v in dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER).items()):
        raise ValueError("Different defensive controls")
    return {(spec,i,slot):record for spec,i,slot,*record in data["rows"]}


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    ident = gear[slot]
    record = measurements(ident in ACTIVE,control=ident in CONTROL).get((spec,ident,slot))
    if (not record or engine!=("paladin" if spec=="paladin-retribution" else "spec")
            or digest(encounter)!=ENCOUNTER or record[2]!=digest(trial)):
        raise ValueError("Unverified defensive profile")
    row = project(catalog,ident,engine,spec,slot,gear)
    if record[:2]!=[digest(catalog.items[ident]),digest(row)]:
        raise ValueError("Changed defensive projection")
    return row,record[3]
