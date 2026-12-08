"""Measure conditional creature bonuses on each eligible fixed combat profile."""
import argparse
from copy import deepcopy
import json
import math
import os
from pathlib import Path
from statistics import mean, stdev
from unittest.mock import patch

from auctions import EquipLimits
from inventory import WOWSIMS
from loot_sources import locations
from market_jobs import demos, import_request
from native_loot import CONDITIONAL, NATIVE_SLOTS
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_pair_effects import digest

# World of Warcraft Forever proto/common.proto, enum MobType.
TYPES = {1:"Beast", 2:"Demon", 3:"Dragonkin", 4:"Elemental", 6:"Humanoid", 8:"Undead"}


def candidates(catalog):
    routes={}
    for slug,zone in locations().items():
        for drop in zone["drops"]:
            item=catalog.items[drop["id"]]
            if item["type"]<=12 and [k for k in CONDITIONAL if item.get(k)]==["mobTypes"]:
                require("alliance" not in drop.get("friendly",[]),"Unverified Alliance route")
                routes.setdefault(drop["id"],[]).append([slug,drop["npcId"]])
    return sorted(routes.items())


def measure(bundle,native,database,report):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog=MarketCatalog.load(database)
    profiles=dict(controls(native,catalog))
    limits=EquipLimits(catalog.items)
    rows=[]
    with Reference(bundle/"score") as direct:
        for ident,routes in candidates(catalog):
            item=catalog.items[ident]
            bonus,=item["scalingOptions"]["0"]["mobTypeStats"]
            creature,=item["mobTypes"]
            require(bonus["mobTypes"]==[creature] and creature!=3,"Invalid versus stats")
            with patch.dict(os.environ,WOWSIMS_CONTROL_ITEM=str(ident)), Reference(bundle/"score-no-mob") as off:
                for spec,(_,_,original,player) in profiles.items():
                    if spec.endswith("-orc-control"):
                        continue
                    for index in player.eligible_slots(item):
                        slot=NATIVE_SLOTS[index]
                        require(ident not in original.values() and limits.valid(original|{slot:ident}),"Invalid preset")
                        p=import_request(deepcopy(demos()[spec]))
                        p["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
                        gear=p["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                        gear[index]={"id":ident}
                        require(sum(g.get("id")==ident for g in gear)==1,"Multiple control copies")
                        target,=p["encounter"]["targets"]
                        require(target["mobType"]=="MobTypeDragonkin","Unexpected target")
                        inactive=direct.score(p)
                        disabled=off.score(p)
                        require(inactive==disabled,"Inactive effect changed fights")
                        target["mobType"]="MobType"+TYPES[creature]
                        active=direct.score(p)
                        removed=off.score(p)
                        restored=p
                        for field,value in bonus["stats"].items():
                            restored=perturb(restored,int(field),value)
                        raw=off.score(restored)
                        diff=[x-y for x,y in zip(active,removed,strict=True)]
                        rows.append(dict(id=ident,slot=slot,spec=spec,routes=routes,creature=creature,
                            bonus=bonus["stats"],inactive=digest(inactive),disabled=digest(disabled),
                            active=digest(active),removed=digest(removed),restored=digest(raw),
                            gain=mean(diff),error=stdev(diff)/math.sqrt(len(diff)),
                            different=sum(x!=y for x,y in zip(active,raw,strict=True))))
                        print(ident,spec,mean(diff),rows[-1]["different"],flush=True)
    require(len(rows)==66 and len({r["id"] for r in rows})==11,"Incomplete conditional domain")
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,iterations=750,seed=3241701,
        rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ("bundle","native","database","report"):
        parser.add_argument("--"+flag,type=Path,required=True)
    measure(**vars(parser.parse_args()))
