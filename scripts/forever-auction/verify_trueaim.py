"""Measure both Trueaim modifiers for every eligible class, alone and together."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import locations
from market_jobs import demos, import_request
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require


def measure(database,bundle,stats,report):
    for folder in (bundle,stats):
        require((folder/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    item = catalog.items[13255]
    require(item["pseudoStats"]==[3 if i==24 else 0 for i in range(40)] and
            item["scalingOptions"]["0"]["stats"]=={"27":218,"37":1},"Changed gloves")
    sources = [[k,d["npcId"]] for k,z in locations().items() for d in z["drops"] if d["id"]==13255]
    require(sources==[["blackrock-spire",9236]],"Wrong source")
    rows = {}
    excluded = []
    with Reference(bundle/"score-skill") as skill,Reference(stats/"score") as direct:
        for spec,raw in sorted(demos().items()):
            q = import_request(deepcopy(raw))
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            player = PlayerGear(q,catalog)
            if not player.eligible_slots(item):
                excluded.append(spec)
                continue
            pack = q["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            pack[6] = {"id":13255}
            trial = PlayerGear(q,catalog)
            require(trial.valid(trial.original) and trial.eligible_slots(item)==(6,),"Illegal gloves")
            full = direct.score(q)
            require(len(full)==750 and min(full)>0 and skill.score(q)==full,"Wrong control scores")
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][6]["id"] += 81000000
            checks = dict(physical=direct.score(perturb(q,37,-1,6)),rangedHit=skill.score(clone),
                          both=skill.score(perturb(clone,37,-1)))
            require(all(len(v)==750 and min(v)>0 for v in checks.values()),"Incomplete comparisons")
            require((checks["physical"]==full)==(spec=="shaman-elemental") and
                    (checks["rangedHit"]!=full)==(spec=="hunter-marksmanship") and
                    (checks["both"]==full)==(spec=="shaman-elemental"),"Unexpected contribution")
            rows[spec] = dict(request=digest(q),full=digest(full),
                removed={k:dict(scores=digest(v),**paired(v,full,1)) for k,v in checks.items()})
            print(spec,rows[spec]["removed"]["both"]["dpsPerUnit"],flush=True)
    require(len(excluded)==5 and set(rows)=={"hunter-marksmanship","paladin-retribution",
            "shaman-elemental","warrior-fury"},"Changed domain")
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,id=13255,item=digest(item),
        sources=sources,iterations=750,rows=rows,excluded=excluded),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","stats","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
