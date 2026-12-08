"""Restrict conditional stats to exact item, class, slot and target controls."""
import hashlib
import json
from pathlib import Path

from inventory import FOREVERSIMS, WOWSIMS
from native_mobs import TYPES
from variants import CATALOG_SHA256

FILE=Path(__file__).with_name("native-mobs.json")
DOMAIN="667e7a70a5fd2a4644ef3c789825cec00d04ff69000d853bd9ae525650659bb9"


def checksum(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def reviewed():
    try:
        table=json.loads(FILE.read_bytes())
        if (checksum(table)!=DOMAIN or table["catalog"]!=CATALOG_SHA256
                or table["native"]!=FOREVERSIMS or table["reference"]!=WOWSIMS):
            raise ValueError("Unverified placements")
        return table
    except (OSError,ValueError,TypeError,KeyError) as exc:
        raise ValueError("Missing or invalid creature controls") from exc


def creature_type(encounter):
    targets=encounter.get("targets")
    if isinstance(targets,list) and len(targets)==1 and isinstance(targets[0],dict):
        named=targets[0].get("mobType")
        for code,name in TYPES.items():
            if named=="MobType"+name:
                return code
    return None


def matches_encounter(encounter,control):
    if creature_type(encounter) is None or creature_type(control)!=3:
        return False
    return encounter|{"targets":[encounter["targets"][0]|{"mobType":"MobTypeDragonkin"}]}==control


def resolved_stats(item,raw,engine,spec,slot,target):
    # The table pins the entire game row, including item flags, scaling
    # options and conditional channels. Never ignore a second type or effect.
    if (type(target) is not int or target not in TYPES or type(item.get("id")) is not int
            or engine!=("paladin" if spec=="paladin-retribution" else "spec")):
        raise ValueError("Invalid creature context")
    table=reviewed()
    ident=item["id"]
    if (table["items"].get(str(ident))!=checksum(item) or [spec,ident,slot,target] not in table["placements"]):
        raise ValueError("Unverified creature placement")
    bonus,=item["scalingOptions"]["0"]["mobTypeStats"]
    result=raw.copy()
    if target in bonus["mobTypes"]:
        for field,value in bonus["stats"].items():
            key=int(field)
            result[key]=result.get(key,0)+value
    return result
